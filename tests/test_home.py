"""집(세탁기 한 대와 휴대폰 하나) 시험. 본체 버튼, 휴대폰 글, 두 마이크로 들어온 말이 한곳에서 규칙대로 처리되는지 본다.

AI 자리에는 미리 준비한 답을 내는 대역(Recorded)을 앉힌다. 검사와 가상 세탁기 시험, 설치와 되돌리기는 진짜를 쓴다. 인터넷은 쓰지 않는다.
"""

import copy
import json
import threading

import pytest

from core.setup import Refused, install, read_setup
from maker.model import Busy, Declined, NoAnswer, Offline, SignInNeeded
from maker.recorded import Recorded
from maker.shapes import Design, SecondLook
from screen.home import HELLO, MAX_LETTERS, PHONE_MIC, WASHER_MIC, Home

ASKED = "밤에는 살살 탈수해 줘."  # 되묻고 나서 만든다
PLAIN = "평일에는 소리를 끄고 주말에는 켜 줘. 그다음 헹굼 한 번, 800으로 6분 탈수하고 휴대폰으로 알려 줘."  # 바로 만든다. 끝나면 알림을 보낸다
LATER = "1200으로 8분 탈수하고 알려 줘. 그 뒤로 30분마다 봐서 내가 문을 안 열었으면 통을 3분 돌려 줘. 많아도 세 번까지만."  # 바로 만든다
DANGER = "120도로 삶아 줘."  # 못 만든다


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path, Recorded())


def offered(home: Home, request: str = PLAIN) -> Home:
    """기능을 만들어 고객의 승낙을 기다리는 데까지."""
    home.say(request)
    if home.talk:
        home.say(home.model.answer(request))
    assert home.status == "승인 대기"
    return home


def put(home: Home, request: str = PLAIN) -> Home:
    offered(home, request).say("넣어 줘")
    assert home.status == "설치됨"
    home.press("updated")  # 표시창의 업데이트 장면이 끝났다
    return home


def mine(home: Home) -> list[str]:
    return [feature.title for feature in read_setup(home.machine.home).features]


def card(home: Home) -> dict:
    return next(message["card"] for message in reversed(home.messages) if "card" in message)


def last(home: Home) -> dict:
    return home.messages[-1]


class Broken:
    """부를 때마다 정해 둔 오류를 내는 대역."""

    name = "대역"

    def __init__(self, error: Exception) -> None:
        self.error = error

    def ask(self, system, text, shape):
        raise self.error


class Slow(Recorded):
    """부르면 풀어 줄 때까지 기다렸다가 준비한 답을 내는 대역. 그 사이에 다른 말이 겹쳐 오게 할 수 있다."""

    def __init__(self) -> None:
        super().__init__()
        self.called, self.go = threading.Event(), threading.Event()

    def ask(self, system, text, shape):
        self.called.set()
        assert self.go.wait(30)
        return super().ask(system, text, shape)


class Lapsing:
    """한 번 되묻고, 대답을 듣고 설계서까지 쓴 뒤에 로그인이 풀리는 대역. 설계서는 준비한 것을 빌려 쓴다."""

    name = "대역"

    def __init__(self, request: str) -> None:
        self.sample = Recorded().find(request)

    def ask(self, system, text, shape):
        if shape is SecondLook:
            return SecondLook(doubts=[])
        if shape is not Design:
            raise SignInNeeded()
        return Design.model_validate(self.sample["design" if "<되물은 것>" in text else "ask"])


# 처음 --------------------------------------------------------------------------


def test_first_screen_greets_and_offers_things_to_say(home):
    view = home.view()
    assert [message["text"] for message in view["phone"]["messages"]] == [HELLO]
    assert view["phone"]["chips"] == home.model.requests()
    assert "준비한 답" in view["phone"]["note"]
    assert view["phone"]["status"] == "" and view["washer"]["said"] is None
    assert view["phone"]["offer"] is None and view["washer"]["offer"] is None  # 고객의 대답을 기다리는 것이 없다
    json.dumps(view, ensure_ascii=False)  # 화면으로 보낼 수 있는 모양이어야 한다


def test_blank_words_do_nothing_and_long_words_are_cut(home):
    home.say("   \n ")
    assert home.turn == 1 and len(home.messages) == 1  # 대화에는 더하지 않고 turn만 올린다. 휴대폰은 turn이 바뀌어야 기다리는 표시를 지운다
    home.say("가" * (MAX_LETTERS * 3))
    assert len(home.messages[1]["text"]) == MAX_LETTERS


def test_sentences_the_customer_reads_first(home):
    assert HELLO == "원하는 세탁을 말해 주세요. 세탁기에 없는 기능이면 새로 만들어서, 넣기 전에 먼저 보여 드릴게요."
    home.say(ASKED)
    assert last(home)["text"] == "만들기 전에 이것만 알려 주세요. 한 번에 이어서 대답해도 돼요."
    home.say(home.model.answer(ASKED))
    assert last(home)["text"] == "새 기능을 만들었어요. 세탁기에 넣기 전에 어떻게 도는지 봐 주세요."
    home.say("넣어 줘")
    assert last(home)["text"] == (
        f"세탁기에 넣었어요. '{mine(home)[0]} 시작해 줘'라고 말하면 바로 돌아요. 조작판의 '내 기능' 버튼으로도 고를 수 있어요. "
        "마음에 안 들면 '되돌려 줘'라고 말해 주세요."
    )


# 말이 기능이 되기까지 ----------------------------------------------------------------


def test_unclear_request_is_asked_before_anything_is_made(home):
    home.say(ASKED)
    assert home.status == "되묻는 중" and home.trail == ["접수", "되묻는 중"]
    assert len(last(home)["asks"]) >= 1 and "card" not in last(home)
    assert home.view()["phone"]["chips"] == [home.model.answer(ASKED)]
    assert mine(home) == []


def test_answer_leads_to_an_offer_that_shows_how_it_will_run(home):
    offered(home, ASKED)
    assert home.trail == ["접수", "되묻는 중", "설계됨", "검사 통과", "시험 통과", "승인 대기"]
    shown = card(home)
    assert shown["state"] == "승인 대기" and shown["title"]
    assert shown["scenes"] and all(scene["rows"] and scene["rows"][-1][1] == "끝" for scene in shown["scenes"])
    assert all(len(row) == 2 and row[0][2] == ":" for scene in shown["scenes"] for row in scene["rows"])
    assert home.view()["phone"]["chips"] == []  # 정하기 전에는 다른 말을 권하지 않는다
    assert mine(home) == []  # 승낙하기 전에는 세탁기에 아무것도 넣지 않는다


def test_request_the_washer_must_not_do_is_refused_with_the_reason(home):
    home.say(DANGER)
    assert home.status == "못 만듦" and home.talk is None and home.offer is None
    assert "95도" in last(home)["text"] and mine(home) == []


def test_unprepared_words_are_not_made_up(home):
    home.say("밤엔 좀 조용하게 해 줄래")
    assert "준비해 둔 말만" in last(home)["text"]
    assert (home.status, home.talk, home.offer, mine(home)) == ("", None, None, [])


def test_asking_can_be_cancelled(home):
    home.say(ASKED)
    home.say("취소해 줘")
    assert home.talk is None and home.status == "" and "그만" in last(home)["text"]
    home.say("전원 켜 줘")  # 그 뒤의 말은 대답으로 듣지 않는다
    assert home.machine.power and home.talk is None


# 준비한 말만 알아들을 때 --------------------------------------------------------------

UNPREPARED = "지금은 AI가 연결되어 있지 않아서, 미리 준비해 둔 말만 알아들어요."


@pytest.mark.parametrize(
    "word",
    [
        "20도로 삶아 줘.",  # 준비한 말은 120도다
        "낮에는 살살 탈수해 줘.",  # 준비한 말은 밤이다
        "밤엔 살살 탈수해 줘",
        "평일에는 소리를 켜고 주말에는 꺼 줘. 그다음 헹굼 한 번, 800으로 6분 탈수하고 휴대폰으로 알려 줘.",  # 켜고 끄는 날이 거꾸로다
        "40도로 30분 빨고, 빨래가 3kg보다 많으면 헹굼 세 번, 아니면 두 번 하고 1000으로 7분 탈수해 줘.",  # 준비한 말은 6kg이다
    ],
)
def test_words_that_only_look_like_prepared_ones_are_not_taken(home, word):
    home.say(word)
    assert last(home)["text"].startswith(UNPREPARED)
    assert (home.status, home.talk, home.offer, home.last) == ("", None, None, None)


@pytest.mark.parametrize("word", ["밤에는 살살 탈수해 줘", "밤에는살살탈수해줘", "  밤에는 살살, 탈수 해 줘~! ", "'밤에는 살살 탈수해 줘?'"])
def test_prepared_words_are_known_whatever_the_spacing_and_marks(home, word):
    home.say(word)
    assert home.status == "되묻는 중" and home.view()["phone"]["chips"] == [home.model.answer(ASKED)]
    home.say(home.model.answer(ASKED).replace(" ", "").replace(".", "!"))  # 대답도 띄어쓰기와 문장부호는 보지 않는다
    assert home.status == "승인 대기"


def test_answer_with_other_numbers_is_not_taken_as_the_prepared_one(home):
    request = "운동복은 따로 관리해 줘."
    home.say(request)
    assert "30도로 25분" in home.model.answer(request)
    home.say("40도로 30분 빨고 헹굼 두 번, 800으로 5분만 탈수해 줘.")  # 준비한 대답과 숫자만 다르다
    assert last(home)["text"].startswith(UNPREPARED) and home.offer is None and "card" not in last(home)


def test_unprepared_words_point_to_things_to_say_on_the_phone(home):
    home.say("밤엔 좀 조용하게 해 줄래")
    assert last(home)["text"] == f"{UNPREPARED} 휴대폰의 '말해 볼 것'에서 골라 주세요."
    view = home.view()["phone"]
    assert view["chips"][view["quick"] :] == home.model.requests()  # 그 말대로 휴대폰에 말해 볼 것이 있다


def test_unprepared_words_while_the_washer_runs_do_not_point_to_the_stop_chip(home):
    put(home).press("start")
    home.say("이불 빨래 코스 만들어 줘", via=WASHER_MIC)
    assert home.view()["phone"]["chips"] == ["멈춰 줘"]  # 지금은 휴대폰에 말해 볼 것이 없다
    assert last(home)["text"] == f"{UNPREPARED} 세탁이 끝나면 휴대폰의 '말해 볼 것'에서 고를 수 있어요."
    assert home.said["aloud"] and home.said["text"] == last(home)["text"]  # 세탁기가 소리 내어 읽어도 맞는 말이다
    home.press("start", 3)  # 멈춰 두면 말해 볼 것이 다시 보인다
    home.say("이불 빨래 코스 만들어 줘")
    assert last(home)["text"] == f"{UNPREPARED} 휴대폰의 '말해 볼 것'에서 골라 주세요."
    assert home.view()["phone"]["chips"] == ["계속해 줘", *home.model.requests()]


def test_unprepared_answer_keeps_the_question_open(home):
    home.say(ASKED)
    trail, asked, number = list(home.trail), list(home.asked), home.view()["phone"]["offer"]
    home.say("밤 10시부터 아침 7시까지야", via=WASHER_MIC)
    said = f"{UNPREPARED} 휴대폰 화면 아래의 준비한 대답을 누르거나, 그만두려면 '그만둘래요'라고 말해 주세요."
    assert last(home)["text"] == said and home.said["text"] == said
    assert home.talk is not None and home.talk.turns == []  # 방금 한 대답만 뺐다
    assert (home.status, home.trail, home.asked) == ("되묻는 중", trail, asked)
    view = home.view()["phone"]
    assert view["chips"] == [home.model.answer(ASKED)] and view["offer"] == number  # 같은 물음이 그대로 기다린다
    home.say(view["chips"][0], offer=number)  # 준비한 대답을 누르면 이어서 만든다
    assert home.status == "승인 대기"
    made_from = json.loads((home.offer.folder / "feature.json").read_text(encoding="utf-8"))["madeFrom"]
    assert made_from == f"{ASKED}\n{home.model.answer(ASKED)}"  # 뺀 대답은 고객이 한 말로 남지 않는다


def test_unprepared_answer_can_still_be_given_up(home):
    home.say(ASKED)
    home.say("밤 10시부터 아침 7시까지야")
    home.say("그만둘래요")
    assert (home.talk, home.status, home.trail) == (None, "", []) and "그만" in last(home)["text"]


def test_question_stays_open_at_the_asked_step_when_sign_in_lapses_midway(tmp_path):
    """진짜 AI가 되묻고 설계서까지 쓴 뒤에 로그인이 풀렸다. 준비한 답으로 바꿔 보니 대답이 준비한 것이 아니다."""
    home = Home(tmp_path, Lapsing(ASKED))
    home.say(ASKED)
    assert not home.prepared and home.trail == ["접수", "되묻는 중"]
    home.say("밤 10시부터 아침 7시까지야")
    assert home.prepared and home.fell
    assert (home.status, home.trail) == ("되묻는 중", ["접수", "되묻는 중"])  # '설계됨'까지 갔던 것을 되물은 데로 돌려놓는다
    assert home.talk.turns == [] and "준비한 대답을 누르거나" in last(home)["text"]
    home.say(home.view()["phone"]["chips"][0])
    assert home.status == "승인 대기" and home.trail == ["접수", "되묻는 중", "설계됨", "검사 통과", "시험 통과", "승인 대기"]


def test_question_is_closed_when_no_prepared_answer_fits_what_was_asked(tmp_path):
    """진짜 AI가 준비하지 않은 부탁에 되물은 뒤에 로그인이 풀렸다. 누를 대답이 없으니 물음을 붙잡아 두지 않는다."""
    home = Home(tmp_path, Lapsing(ASKED))
    home.say("이불은 살살 빨아 줘")
    assert home.status == "되묻는 중"
    home.say("밤 10시부터 아침 7시까지야")
    assert home.prepared and (home.talk, home.status, home.trail) == (None, "", [])
    assert last(home)["text"] == f"{UNPREPARED} 휴대폰의 '말해 볼 것'에서 골라 주세요."


# 승낙 --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "word", ["응", "네, 넣어 주세요.", "세탁기에 넣어줘", "좋아요!", "그래 설치해 줘", "어 넣어", "네", "네.", "네!", "넣어 줘", "넣어 줘!"]
)
def test_yes_in_words_installs(home, word):
    offered(home).say(word)
    assert home.status == "설치됨" and home.offer is None and len(mine(home)) == 1
    assert card(home)["state"] == "설치됨"
    assert home.machine.chosen().mine and home.machine.update["course"] == mine(home)[0]


@pytest.mark.parametrize("word", ["아니", "넣지 마세요", "취소해 줘", "안 넣을래", "됐어", "넣지 마.", "아니요!"])
def test_no_in_words_leaves_the_washer_alone(home, word):
    offered(home).say(word)
    assert home.offer is None and mine(home) == [] and home.status == ""
    assert card(home)["state"] == "넣지 않음" and home.machine.update is None


@pytest.mark.parametrize("word", ["...", "?", "음", "넣을까 말까", "탈수 600으로 바꿔서 만들어 줘", ASKED])
def test_anything_else_is_neither_yes_nor_no(home, word):
    offered(home).say(word)
    assert home.offer is not None and mine(home) == [] and card(home)["state"] == "승인 대기"
    assert "넣을지 정해" in last(home)["text"]


@pytest.mark.parametrize(
    "word",
    ["네?", "어?", "어...", "그래?", "맞아?", "예?", "응?", "넣어?", "네…", "네？", "네..", "네?!", "넣어 줘...", "아니?", "아니...", "넣지 마…", "됐어?"],
)
@pytest.mark.parametrize("via", ["", WASHER_MIC])
def test_asking_back_or_hesitating_is_neither_yes_nor_no(home, word, via):
    offered(home).say(word, via)
    assert home.offer is not None and mine(home) == [] and card(home)["state"] == "승인 대기"  # 넣지도 버리지도 않는다
    assert last(home)["text"].startswith(f"먼저 '{home.offer.title}' 기능을 세탁기에 넣을지 정해 주세요.")


# 보지 못한 물음과 제안 ---------------------------------------------------------------


def test_second_yes_sent_before_the_offer_was_shown_does_not_install(home):
    """되묻는 말에 대답하고, 답이 오기 전에 '응'을 한 번 더 보냈다. 화면은 그 사이 생긴 제안을 아직 그리지 않았다."""
    home.say(ASKED)
    asked = home.view()["phone"]["offer"]
    assert asked is not None and home.view()["washer"]["offer"] == asked
    home.say(home.model.answer(ASKED), offer=asked)
    assert home.status == "승인 대기"
    home.say("응", offer=asked)
    assert home.offer is not None and mine(home) == [] and "넣을지 정해" in last(home)["text"]
    offer = home.view()["phone"]["offer"]  # 이제 제안을 보았다
    assert offer not in (None, asked) and home.view()["washer"]["offer"] == offer
    home.say("응", offer=offer)
    assert home.status == "설치됨" and len(mine(home)) == 1
    assert home.view()["phone"]["offer"] is None


def test_yes_said_while_nothing_was_on_screen_does_not_accept_what_came_since(home):
    assert home.view()["phone"]["offer"] is None
    home.say(PLAIN)  # 제안이 생겼지만 화면은 아직 그리지 않았다
    for word in ("응", "아니"):
        home.say(word, offer=None)
        assert home.offer is not None and mine(home) == [] and card(home)["state"] == "승인 대기"
        assert "넣을지 정해" in last(home)["text"]
    home.say("전원 켜 줘", offer=None)  # 버튼 같은 짧은 말은 보지 못한 제안과 상관없이 한다
    assert home.machine.power and home.offer is not None


def test_words_said_before_the_question_was_shown_are_not_taken_as_its_answer(home, monkeypatch):
    home.say(ASKED)  # 물음이 생겼지만 화면은 아직 그리지 않았다
    calls, ask = [], home.model.ask
    monkeypatch.setattr(home.model, "ask", lambda *order: calls.append(order) or ask(*order))
    home.say(home.model.answer(ASKED), offer=None)
    assert last(home)["text"] == "아직 앞의 부탁을 만드는 중이었어요. 휴대폰에 뜬 물음을 보고 대답해 주세요."
    assert home.talk.turns == [] and home.status == "되묻는 중" and calls == []  # 대답으로 붙이지 않고, AI도 부르지 않는다
    home.say("전원 켜 줘", offer=None)  # 버튼 같은 짧은 말은 그대로 한다
    assert home.machine.power and home.talk.turns == [] and calls == []
    home.say(home.model.answer(ASKED), offer=home.view()["phone"]["offer"])  # 물음을 보고 한 대답은 받는다
    assert home.status == "승인 대기" and calls


def test_every_new_question_and_offer_gets_its_own_number(home):
    seen = []
    for request in (ASKED, PLAIN, LATER):
        home.say(request)
        seen.append(home.view()["phone"]["offer"])
        if home.talk:
            home.say(home.model.answer(request))
            seen.append(home.view()["phone"]["offer"])
        home.say("넣지 마")
        assert home.view()["phone"]["offer"] is None
    assert seen == [1, 2, 3, 4]


def test_words_that_overlap_are_taken_one_at_a_time(tmp_path):
    """화면은 앞의 말을 처리하는 중에 다음 말을 다른 스레드로 보낼 수 있다. 뒤의 말은 앞의 말이 끝난 뒤에 듣는다."""
    model = Slow()
    home = Home(tmp_path, model)
    errors = []

    def say(*words, **more) -> threading.Thread:
        def run() -> None:
            try:
                home.say(*words, **more)
            except Exception as error:  # 스레드에서 죽은 것을 시험이 알 수 있게 모은다
                errors.append(error)

        thread = threading.Thread(target=run)
        thread.start()
        return thread

    first = say(ASKED)
    assert model.called.wait(30)  # 앞의 말이 AI를 기다리고 있다
    answer = say(model.answer(ASKED), offer=None)  # 화면에 아직 물음이 없을 때 보낸 말
    answer.join(0.3)
    assert answer.is_alive() and [message["who"] for message in home.messages] == ["ai", "me"]  # 뒤의 말은 아직 듣지 않았다
    model.go.set()
    first.join(30)
    answer.join(30)
    assert not first.is_alive() and not answer.is_alive() and errors == []
    assert [message["who"] for message in home.messages] == ["ai", "me", "ai", "me", "ai"]  # 앞의 말에 물음으로 답한 뒤에 뒤의 말을 들었다
    assert "asks" in home.messages[2] and "물음을 보고" in last(home)["text"]
    assert home.status == "되묻는 중" and home.talk.turns == [] and home.turn == 2


def test_buttons_do_the_same_as_words(home):
    offered(home).act("yes", home.view()["phone"]["seen"])
    assert home.status == "설치됨" and len(mine(home)) == 1
    home.act("undo")
    assert home.status == "되돌림" and mine(home) == [] and card(home)["state"] == "되돌림"
    offered(home, LATER).act("no")
    assert mine(home) == [] and card(home)["state"] == "넣지 않음"


def test_short_orders_still_work_while_an_offer_waits(home):
    offered(home).say("전원 켜 줘")
    assert home.machine.power and home.offer is not None and mine(home) == []


def test_offer_is_refused_when_the_washer_changed_since_it_was_shown(home, tmp_path):
    offered(home)
    seen = home.view()["phone"]["seen"]
    other = Home(tmp_path / "other", Recorded())
    install(home.machine.home, offered(other, LATER).offer.folder, seen)  # 그 사이 다른 기능이 들어왔다
    home.act("yes", seen)
    assert "바뀌었" in last(home)["text"] and home.offer is not None and len(mine(home)) == 1
    home.act("yes", home.view()["phone"]["seen"])  # 지금 모습을 보고 다시 누르면 들어간다
    assert len(mine(home)) == 2 and home.status == "설치됨"


def test_nothing_is_installed_while_the_washer_runs(home):
    put(home).press("start")
    offered(home, LATER).say("넣어 줘")
    assert "도는 중" in last(home)["text"] and len(mine(home)) == 1 and home.offer is not None


def test_paused_washer_is_not_called_running_and_is_told_what_to_do(home):
    put(home).press("start")
    offered(home, LATER)
    home.press("start", 3)  # 본체에서 멈춰 두었다
    assert home.machine.run.washer.state == "PAUSE"
    for put_in in (lambda: home.say("넣어 줘"), lambda: home.act("yes", home.view()["phone"]["seen"])):
        put_in()
        assert last(home)["text"] == home.machine.cannot("넣을")  # 본체 버튼이 하는 말과 한곳에서 나온다
        assert "넣을 수 없어요" in last(home)["text"] and "도는 중" not in last(home)["text"]  # 멈춰 있는데 돈다고 하지 않는다
        assert len(mine(home)) == 1 and home.offer is not None
    home.press("start")  # 들은 대로 시작을 눌러 끝까지 돌리면
    home.press("done")
    home.say("넣어 줘")
    assert home.status == "설치됨" and len(mine(home)) == 2


def test_paused_washer_only_suggests_what_works(home):
    put(home).press("start")
    home.press("start", 3)
    view = home.view()["phone"]
    assert view["can_undo"] and view["chips"] == ["계속해 줘", *home.model.requests()] and view["quick"] == 1
    home.say("계속해 줘")  # 권한 말은 그대로 된다
    assert home.machine.run.playing and home.view()["phone"]["chips"] == ["멈춰 줘"]


def test_pressing_buttons_with_nothing_offered_is_harmless(home):
    for name in ("yes", "no", "undo", "nonsense"):
        home.act(name)
    assert mine(home) == [] and home.status == ""


# 넣은 기능 쓰기와 되돌리기 ------------------------------------------------------------


def test_installed_feature_runs_from_the_body_or_by_word(home):
    put(home)
    title = mine(home)[0]
    assert f"{title} 시작해 줘" in home.view()["phone"]["chips"]
    home.say(f"{title} 시작해 줘")
    run = home.machine.run
    assert run.playing and run.title == title and run.washer.state == "END"
    assert home.view()["phone"]["chips"] == ["멈춰 줘"]


def test_quick_counts_the_chips_that_work_right_away(home):
    """chips의 앞에서 quick개는 지금 바로 되는 말이고, 그 뒤는 휴대폰이 '말해 볼 것'으로 따로 보여 준다."""
    ideas = home.model.requests()

    def shelf() -> tuple[list[str], list[str]]:
        phone = home.view()["phone"]
        return phone["chips"][: phone["quick"]], phone["chips"][phone["quick"] :]

    assert shelf() == ([], ideas)
    home.say(ASKED)
    assert shelf() == ([home.model.answer(ASKED)], [])  # 되묻는 중에는 준비한 대답
    home.say(home.model.answer(ASKED))
    assert shelf() == ([], [])  # 정하기 전에는 아무것도 권하지 않는다
    home.say("넣어 줘")
    home.press("updated")
    first = mine(home)[0]
    assert shelf() == ([f"{first} 시작해 줘", "되돌려 줘"], ideas)
    put(home, LATER)
    assert shelf() == ([f"{first} 시작해 줘", f"{mine(home)[1]} 시작해 줘", "되돌려 줘"], ideas)
    home.press("start")
    assert shelf() == (["멈춰 줘"], [])
    home.press("start", 3)
    assert shelf() == (["계속해 줘"], ideas)


def test_feature_whose_title_cannot_be_said_is_not_offered_by_word(tmp_path):
    """글자나 숫자가 하나도 없는 제목은 말로 부를 수 없다. 조작판의 '내 기능' 버튼으로만 고른다."""
    sample = copy.deepcopy(Recorded().find(PLAIN))
    sample["design"]["title"] = "~!!~"
    home = put(Home(tmp_path, Recorded([sample])))
    assert mine(home) == ["~!!~"]
    assert last(home)["text"] == "세탁기에 넣었어요. 조작판의 '내 기능' 버튼으로 고를 수 있어요. 마음에 안 들면 '되돌려 줘'라고 말해 주세요."
    phone = home.view()["phone"]
    assert phone["chips"] == ["되돌려 줘", PLAIN] and phone["quick"] == 1
    home.press("mine")  # 안내한 대로 조작판에서는 고를 수 있다
    home.press("start")
    assert home.machine.run.title == "~!!~"


def test_undo_by_word_takes_the_feature_out(home):
    put(home).say("되돌려 줘")
    assert home.status == "되돌림" and mine(home) == [] and card(home)["state"] == "되돌림"
    assert not home.machine.chosen().mine and not home.view()["phone"]["can_undo"]


def test_undo_waits_until_the_washer_stops(home):
    put(home).press("start")
    home.say("되돌려 줘")
    assert len(mine(home)) == 1 and home.status == "설치됨" and card(home)["state"] == "설치됨"


@pytest.mark.parametrize("word", ["멈춰 줘", "빨리 좀 멈춰 주세요", "멈춰! 물이 새!", "세탁 그만"], ids=["plain", "hurried", "urgent", "enough"])
def test_stop_is_obeyed_even_while_a_question_waits(home, word):
    put(home).press("start")
    home.say(ASKED)
    home.say(word, minute=3)  # 무엇이 멈추라는 말인지는 commands.stops가 정한다. 물음의 대답으로 AI에게 가지 않는다
    assert home.machine.run.washer.state == "PAUSE" and home.talk is not None and home.status == "되묻는 중"
    assert home.talk.turns == []


def test_feature_too_long_to_keep_is_given_up_with_a_sentence(home, monkeypatch):
    def too_long(*package):
        raise ValueError("제목은 200자, 고객의 말은 4000자까지만 됨")

    monkeypatch.setattr("screen.home.save", too_long)  # AI가 지은 제목이 꾸러미에 적을 수 있는 길이를 넘었다
    home.say(PLAIN)
    assert "너무 길어서" in last(home)["text"] and (home.status, home.talk, home.offer) == ("", None, None)
    assert not any("card" in message for message in home.messages)
    home.say(DANGER)  # 그 뒤의 말은 새 부탁으로 받는다
    assert home.status == "못 만듦"


def test_undo_button_is_refused_when_the_washer_changed_since_the_phone_showed_it(home, tmp_path):
    seen = put(home).view()["phone"]["seen"]
    put(Home(tmp_path, Recorded()), LATER)  # 그 사이 같은 세탁기에 다른 기능이 들어왔다. 이 휴대폰은 아직 그리지 않았다
    home.act("undo", seen)
    assert "바뀌었" in last(home)["text"] and len(mine(home)) == 2 and card(home)["state"] == "설치됨"
    home.act("undo", home.view()["phone"]["seen"])  # 지금 모습을 보고 다시 누르면 되돌린다
    assert len(mine(home)) == 1 and last(home)["text"].startswith("되돌렸어요.")


def test_only_the_card_of_the_feature_taken_out_is_marked_undone(home, tmp_path):
    title = mine(put(home))[0]
    put(Home(tmp_path, Recorded()), LATER)  # 이 대화에 카드가 없는 기능이 그 뒤에 들어왔다
    home.say("되돌려 줘")  # 빠지는 것은 뒤에 들어온 기능이다
    assert mine(home) == [title] and card(home)["state"] == "설치됨" and home.status == "되돌림"
    home.say("되돌려 줘")
    assert mine(home) == [] and card(home)["state"] == "되돌림"


# 세탁기와 휴대폰 사이 --------------------------------------------------------------


def test_words_typed_on_the_phone_are_not_spoken_by_the_washer(home):
    home.say(DANGER)
    home.say("전원 켜 줘", via=PHONE_MIC)
    assert home.said is None and home.messages[-2]["via"] == PHONE_MIC


def test_washer_mic_is_answered_aloud_and_kept_on_the_phone(home):
    home.say(ASKED, via=WASHER_MIC)
    assert home.messages[1] == {"id": 2, "who": "me", "text": ASKED, "via": WASHER_MIC}
    assert home.said["aloud"] and all(ask in home.said["text"] for ask in last(home)["asks"])
    first = home.said["id"]
    home.say(home.model.answer(ASKED), via=WASHER_MIC)
    assert home.said["id"] == first + 1 and card(home)["title"] in home.said["text"] and "넣어 줘" in home.said["text"]
    home.say("넣어 줘", via=WASHER_MIC)
    assert home.status == "설치됨" and "넣었어요" in home.said["text"]


def test_body_buttons_are_answered_on_the_washer_not_the_phone(home):
    put(home).press("start")
    before = len(home.messages)
    home.press("temp", 5)
    assert "도는 중" in home.said["text"] and not home.said["aloud"] and len(home.messages) == before


def test_notification_reaches_the_phone_once_when_the_screen_gets_there(home):
    put(home).press("start")
    at, text = next((at, text) for at, text in home.machine.run.washer.notes if text.startswith("알림: "))
    pushes = lambda: [message for message in home.messages if message["who"] == "push"]  # noqa: E731
    home.press("note", at - 1)
    assert pushes() == []
    home.press("note", at)
    home.press("note", at)
    home.press("done")
    assert [push["text"] for push in pushes()] == [text.removeprefix("알림: ")]
    assert pushes()[0]["time"] == home.machine.run.washer.clock(at)


def test_notification_is_not_lost_when_the_run_is_skipped_to_the_end(home):
    put(home).press("start")
    home.press("done")
    assert [message["who"] for message in home.messages].count("push") == 1


# AI가 말썽일 때 ------------------------------------------------------------------


def test_prepared_answers_take_over_when_not_signed_in(tmp_path):
    home = Home(tmp_path, Broken(SignInNeeded()))
    assert not home.prepared
    home.say(ASKED)
    assert home.prepared and home.status == "되묻는 중"
    note = home.view()["phone"]["note"]
    assert "준비한 답" in note and "받아들여지지" in note  # 키가 30일 만에 꺼졌을 때 까닭을 알 수 있게


def test_home_picks_the_connected_ai_and_falls_back_to_prepared_answers(tmp_path, monkeypatch):
    monkeypatch.setattr("screen.home.connected", lambda: None)
    home = Home(tmp_path / "하나")
    assert home.prepared and home.view()["phone"]["note"] == "AI가 연결되지 않아 미리 준비한 답으로 보여 줘요"
    real = Broken(NoAnswer())
    monkeypatch.setattr("screen.home.connected", lambda: real)
    home = Home(tmp_path / "둘")
    assert home.model is real and not home.prepared and home.view()["phone"]["note"] == ""


@pytest.mark.parametrize(
    "error, word",
    [
        (NoAnswer(), "한 번 더"),
        (Busy(), "몰렸"),
        (Busy(today=True), "내일"),
        (Declined(500, "서버가 바쁨"), "500"),
        (Offline(), "연결"),
    ],
)
def test_ai_trouble_is_told_plainly_and_leaves_nothing_half_done(tmp_path, error, word):
    home = Home(tmp_path, Broken(error))
    home.say(ASKED)
    assert word in last(home)["text"]
    assert (home.talk, home.offer, home.status, mine(home)) == (None, None, "", [])
    home.say("전원 켜 줘")  # 그 뒤에도 평소처럼 쓸 수 있다
    assert home.machine.power


@pytest.mark.parametrize(
    "error, at_first, after_a_question",
    [
        (NoAnswer(), "AI에게서 쓸 수 있는 답을 받지 못했어요. 한 번 더 말해 주세요.", "AI에게서 쓸 수 있는 답을 받지 못했어요. 처음 부탁부터 다시 말해 주세요."),
        (Busy(), "AI에 요청이 너무 많이 몰렸어요. 잠시 뒤에 다시 말해 주세요.", "AI에 요청이 너무 많이 몰렸어요. 잠시 뒤에 처음 부탁부터 다시 말해 주세요."),
        (Busy(today=True), "AI를 오늘 쓸 수 있는 횟수를 다 썼어요. 내일 다시 말해 주세요.", "AI를 오늘 쓸 수 있는 횟수를 다 썼어요. 내일 처음 부탁부터 다시 말해 주세요."),
        (Declined(500, "서버가 바쁨"), "AI가 요청을 받지 않았어요(500). 잠시 뒤에 다시 말해 주세요.", "AI가 요청을 받지 않았어요(500). 잠시 뒤에 처음 부탁부터 다시 말해 주세요."),
        (Offline(), "AI에 연결하지 못했어요. 인터넷 연결을 확인하고 다시 말해 주세요.", "AI에 연결하지 못했어요. 인터넷 연결을 확인하고 처음 부탁부터 다시 말해 주세요."),
    ],
    ids=["no-answer", "busy", "busy-today", "declined", "offline"],
)
def test_ai_trouble_after_a_question_says_to_start_from_the_first_request(home, error, at_first, after_a_question):
    """되물은 뒤의 대답에서 말썽이면 대화를 닫는다. 대답만 다시 말하면 새 부탁으로 들리므로 처음 부탁부터 말하게 한다."""
    working, home.model = home.model, Broken(error)
    home.say(ASKED)
    assert last(home)["text"] == at_first  # 첫 부탁에서의 말은 그대로다
    home.model = working
    home.say(ASKED)
    assert home.status == "되묻는 중"
    home.model = Broken(error)
    home.say("밤 10시부터 아침 7시까지야")
    assert last(home)["text"] == after_a_question
    assert (home.talk, home.offer, home.status, home.trail, mine(home)) == (None, None, "", [], [])


# 세탁기의 기록을 읽지 못할 때 -----------------------------------------------------------

def spoil(home: Home) -> str:
    """세탁기의 기록(setup.json)을 읽을 수 없는 글로 바꿔 놓고, 그때 세탁기가 대는 까닭을 돌려준다."""
    home.machine.home.mkdir(parents=True, exist_ok=True)
    (home.machine.home / "setup.json").write_text("{깨진 글", encoding="utf-8")
    with pytest.raises(Refused) as refused:
        read_setup(home.machine.home)
    return str(refused.value)


def test_screen_keeps_the_last_readable_record_and_actions_say_why_they_fail(home):
    put(home)
    title = mine(home)[0]
    before = home.view()
    why = spoil(home)
    view = home.view()  # 죽지 않고 마지막으로 읽은 모습으로 그린다
    assert view["phone"]["seen"] == before["phone"]["seen"] == 1 and view["phone"]["can_undo"]
    assert view["phone"]["chips"] == before["phone"]["chips"] and f"{title} 시작해 줘" in view["phone"]["chips"]
    json.dumps(view, ensure_ascii=False)
    for do in (lambda: home.say("되돌려 줘"), lambda: home.act("undo"), lambda: home.say(f"{title} 시작해 줘"), lambda: home.say(LATER)):
        do()
        assert last(home)["text"] == why and (home.status, home.talk, home.offer) == ("설치됨", None, None)
    assert card(home)["state"] == "설치됨" and home.machine.run is None
    home.say("문 열어 줘")  # 기록과 상관없는 일은 그대로 된다
    assert home.machine.door_open and last(home)["text"] != why
    home.press("mine")
    assert home.said["text"] == why


def test_offer_made_before_the_record_broke_is_kept_and_says_why_it_cannot_go_in(home):
    offered(home)
    why = spoil(home)
    for do in (lambda: home.say("넣어 줘"), lambda: home.act("yes", home.view()["phone"]["seen"])):
        do()
        assert last(home)["text"] == why and home.offer is not None and card(home)["state"] == "승인 대기"
    home.act("no")
    assert home.offer is None and card(home)["state"] == "넣지 않음"


def test_home_opens_with_no_features_when_the_record_was_never_readable(tmp_path):
    (tmp_path / "washer").mkdir()
    (tmp_path / "washer" / "setup.json").write_text("[", encoding="utf-8")
    home = Home(tmp_path, Recorded())
    phone = home.view()["phone"]
    assert (phone["seen"], phone["can_undo"], phone["chips"]) == (0, False, home.model.requests())
    home.say(PLAIN)
    assert last(home)["text"] == spoil(home) and home.offer is None and home.talk is None
    (tmp_path / "washer" / "setup.json").unlink()  # 기록이 다시 읽히면 평소대로 돌아온다
    put(home)
    assert len(mine(home)) == 1
