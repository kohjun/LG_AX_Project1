"""화면 제작의 시험. AI 자리에 대역을 두고, 아는 말은 AI 없이, 새 말은 AI의 계획대로 되는지 본다."""

import json

import pytest

from core.menu import Menu
from core.order import ORDERING, PAID, PAYING
from core.table import Table
from maker.make import CALLS, Maker, ready
from maker.model import Fake, ModelError


@pytest.fixture
def menu():
    return Menu.from_file()


def seated(menu, answers=None, cart=(), **options):
    """대역 AI가 붙은 테이블. (테이블, 대역)"""
    fake = Fake(answers) if answers is not None else None
    table = Table(menu, number=3, maker=Maker(fake, **options))
    table.start()
    for menu_id, qty in cart:
        table.order.add_item(menu_id, qty)
    table.touch("home")
    return table, fake


def steps(*each):
    return json.dumps({"steps": list(each)}, ensure_ascii=False)


def show(*menu_ids, say="골라 주세요.", **more):
    spec = {"screen": "menu_list", "say": say, "parts": [{"part": "menu_card", "menu_id": i} for i in menu_ids], **more}
    return {"tool": "show", "spec": spec}


def lines(table):
    return [(line.menu_id, line.qty) for line in table.order.lines]


def cards(table):
    return [part["menu_id"] for part in table.spec["parts"] if part["part"] == "menu_card"]


# 아는 말: AI를 부르지 않는다


def test_known_speech_never_reaches_the_ai(menu):
    table, fake = seated(menu, [])
    for say in ("글자가 너무 작아요", "English, please", "Bibimbap, please", "결제할게요", "직원 불러 주세요"):
        turn = table.hear(say)
        assert turn["maker"]["route"] == "known" and turn["maker"]["calls"] == 0 and turn["error"] is None
    assert fake.asked == []


def test_bigger_text_goes_up_in_steps_and_stops_at_the_limit(menu):
    table, _ = seated(menu, [])
    assert table.hear("글자가 너무 작아요")["reply"] == "done" and table.style["text_scale"] == 1.3
    assert table.spec["screen"] == "menu_list"  # 보던 화면이 새 크기로 다시 그려진다
    table.hear("더 크게 해 주세요")
    assert table.style["text_scale"] == 1.5
    turn = table.hear("더 크게 해 주세요")
    assert turn["reply"] == "say" and "가장 큰" in table.spec["say"] and table.style["text_scale"] == 1.5


def test_the_biggest_at_once(menu):
    table, _ = seated(menu, [])
    table.hear("글씨 아주 크게요")
    assert table.style["text_scale"] == 1.5


def test_text_cannot_go_below_the_criteria(menu):
    table, _ = seated(menu, [])
    turn = table.hear("글씨 좀 작게 해 주세요")
    assert turn["reply"] == "refuse" and table.style == {} and "가장 작은" in table.spec["say"]
    table.hear("글자가 너무 작아요")
    assert table.hear("원래대로 해 주세요")["reply"] == "done" and table.style["text_scale"] == 1.0


def test_language_follows_the_guest(menu):
    table, _ = seated(menu, [])
    assert table.hear("English, please")["reply"] == "done" and table.lang == "en"
    turn = table.hear("in English")
    assert turn["reply"] == "say" and table.spec["say"] == "This is already in English."
    table.hear("한국어로 해 주세요")
    assert table.lang == "ko"


def test_an_order_by_name_is_added_and_the_screen_shows_the_new_total(menu):
    table, _ = seated(menu, [])
    turn = table.hear("비빔밥 하나랑 식혜 둘 주세요")
    assert lines(table) == [("M005", 1), ("M022", 2)] and turn["reply"] == "done"
    assert "합계" in table.spec["say"] and table.order.status == ORDERING and not table.order.confirmed


def test_a_sold_out_menu_is_not_added_and_similar_ones_are_shown(menu):
    table, _ = seated(menu, [])
    turn = table.hear("제육볶음 하나 주세요")
    assert lines(table) == [] and turn["reply"] == "show" and turn["error"] is None
    assert "품절" in table.spec["say"] and cards(table)[0] == "M001"  # 달라고 한 메뉴를 빼지 않고 품절로 보여 준다
    assert "open:M001" not in [target.act for target in table.screen().targets]  # 눌러서 담을 수는 없다
    rest = cards(table)[1:]
    assert rest and all(menu.get(i).category == "grill" and not menu.get(i).sold_out for i in rest)


def test_a_shared_name_is_asked_back_and_the_answer_keeps_the_count(menu):
    table, fake = seated(menu, [])
    turn = table.hear("찌개 두 개 주세요")
    assert turn["reply"] == "ask" and lines(table) == []
    assert table.spec["parts"][0]["answers"] == ["김치찌개", "순두부찌개", "된장찌개"]
    turn = table.touch("answer:2")
    assert lines(table) == [("M012", 2)] and table.spec["screen"] == "menu_list"  # 물음이 화면에 남지 않는다
    assert table.spec["point_at"] == "total" and fake.asked == []


def test_the_pending_question_does_not_outlive_the_next_words(menu):
    table, _ = seated(menu, [])
    table.hear("찌개 두 개 주세요")
    table.hear("메뉴판 보여 주세요")
    table.hear("된장찌개")  # 이제는 물음의 답이 아니다. 그 메뉴를 보여 줄 뿐이다
    assert lines(table) == [] and table.spec["screen"] == "menu_detail"


def test_a_bare_name_opens_the_menu_and_a_shared_bare_name_lists_them(menu):
    table, _ = seated(menu, [])
    assert table.hear("비빔밥")["reply"] == "show" and table.spec["parts"][0]["menu_id"] == "M005"
    table.hear("국수")
    assert cards(table) == ["M015", "M016", "M017"] and lines(table) == []


def test_speech_alone_never_reaches_payment(menu):
    table, _ = seated(menu, [], cart=[("M005", 1)])
    turn = table.hear("카드로 결제할게요")
    assert turn["reply"] == "guide" and table.order.status == ORDERING and not table.order.confirmed
    assert table.spec["screen"] == "cart" and table.spec["point_at"] in ("confirm", "next")
    table.touch("cart")
    table.touch("confirm")
    table.hear("카드로 결제할게요")
    assert table.order.status == PAYING and table.spec["screen"] == "pay_wait"
    table.present()
    assert table.order.status == PAID


def test_paying_or_looking_with_nothing_in_the_cart_gets_one_line(menu):
    table, _ = seated(menu, [])
    for say in ("결제할게요", "담은 거 보여 주세요"):
        assert table.hear(say)["reply"] == "say" and "담은 것이 없어요" in table.spec["say"]
    table.hear("비빔밥 주세요")
    assert table.hear("담은 거 보여 주세요")["reply"] == "show" and table.spec["screen"] == "cart"


def test_staff_and_cancel_by_voice(menu):
    table, _ = seated(menu, [], cart=[("M005", 1)])
    assert table.hear("직원 불러 주세요")["reply"] == "staff" and len(table.staff_calls) == 1
    turn = table.hear("주문 취소해 주세요")  # 취소는 손님이 눌러야 한다. 말로는 지워지지 않는다
    assert turn["reply"] == "say" and "취소" in table.spec["say"] and lines(table) == [("M005", 1)]


def test_without_an_ai_new_speech_falls_back_to_the_basic_question(menu):
    table = Table(menu, maker=Maker())
    table.start()
    turn = table.hear("아이가 먹을 만한 거 있어요?")
    assert turn["maker"]["route"] == "none" and turn["reply"] == "ask" and table.spec["screen"] == "ask"
    assert table.hear("비빔밥 하나 주세요")["maker"]["route"] == "known"


# 새 말: AI의 계획대로


def test_new_speech_goes_to_the_ai_with_the_guide_the_state_and_the_words(menu):
    table, fake = seated(menu, [steps(show("M012", "M013"))], cart=[("M005", 2)])
    turn = table.hear("안 매운 국물 있어요?")
    system, text = fake.asked[0]
    assert "M012" in system and "된장찌개" in system and "# 도구" in system
    assert '"안 매운 국물 있어요?"' in text and "줄 1: M005 비빔밥 2개" in text
    assert turn["reply"] == "show" and cards(table) == ["M012", "M013"] and table.shown[-1]["by"] == "maker"
    assert turn["maker"] == {**turn["maker"], "route": "new", "calls": 1, "problems": [], "error": None}


def test_a_plan_can_change_the_order_the_style_and_the_screen_in_one_go(menu):
    plan = steps(
        {"tool": "set_style", "text_scale": 1.3, "lang": "en"},
        {"tool": "add_item", "menu_id": "M009", "qty": "2", "options": {"G01": "mild", "G03": ["rice"]}},
        {"tool": "set_option", "line_id": 1, "group": "G02", "choice": "large"},
        {"tool": "set_qty", "line_id": 1, "qty": 3},
        {"tool": "show", "spec": {"screen": "cart", "say": "Please check. Total {total}.", "parts": [{"part": "cart"}]}},
    )
    table, _ = seated(menu, [plan], cart=[("M007", 1)])
    turn = table.hear("…")
    assert turn["maker"]["did"] == ["set_style", "add_item", "set_option", "set_qty", "show"] and turn["error"] is None
    assert table.style == {"text_scale": 1.3, "lang": "en"} and lines(table) == [("M007", 3), ("M009", 2)]
    assert table.order.lines[0].options["G02"] == "large" and table.order.lines[1].options["G01"] == "mild"
    assert table.spec["screen"] == "cart" and table.shown[-1]["pass"]


@pytest.mark.parametrize("step, reply", [
    ({"tool": "ask_back", "question": "어떤 종류로 드릴까요?", "answers": ["밥", "면"]}, "ask"),
    ({"tool": "refuse", "text": "가격은 가릴 수 없어요."}, "refuse"),
    ({"tool": "say", "text": "김치찌개는 매운 편이에요."}, "say"),
    ({"tool": "call_staff", "reason": "원산지를 물음"}, "staff"),
    ({"tool": "start_pay"}, "guide"),
])
def test_each_way_of_answering(step, reply, menu):
    table, _ = seated(menu, [steps(step)], cart=[("M010", 1)])
    before = table.order.to_dict()
    assert table.hear("…")["reply"] == reply and table.order.to_dict() == before


def test_a_blocked_screen_goes_back_to_the_ai_with_the_reason(menu):
    bad = steps(show("M012", say="된장찌개는 9,000원이에요."))  # 금액을 직접 적었다
    table, fake = seated(menu, [bad, steps(show("M012", say="된장찌개예요."))])
    turn = table.hear("된장찌개 얼마예요?")
    assert turn["maker"]["calls"] == 2 and turn["reply"] == "show" and table.spec["say"] == "된장찌개예요."
    assert len(table.blocked) == 1 and all(look["pass"] for look in table.shown)  # 걸린 화면은 손님이 보지 못했다
    again = fake.asked[1][1]
    assert "# 방금 낸 계획의 결과" in again and "금액을 직접 적지 않음" in again and "2번 더" in again
    assert "금액을 직접 적지 않음" in turn["maker"]["problems"][0]


def test_done_steps_are_not_done_twice(menu):
    first = steps({"tool": "add_item", "menu_id": "M005"}, show("M999"))
    table, fake = seated(menu, [first, steps(show("M005", say="담았어요."))])
    table.hear("비빔밥 하나 주고 보여 줘요")
    assert lines(table) == [("M005", 1)] and cards(table) == ["M005"]
    again = fake.asked[1][1]
    assert "됨: add_item M005" in again and "줄 1: M005 비빔밥 1개" in again  # 다시 물을 때는 그사이 바뀐 상태를 준다


@pytest.mark.parametrize("bad", [
    "죄송합니다.",
    steps({"tool": "confirm"}),
    steps({"tool": "add_item", "menu_id": "M005", "price": 100}),
    steps({"tool": "add_item", "menu_id": "M404"}),
    steps({"tool": "add_item", "menu_id": "M001"}),  # 품절
    steps({"tool": "set_qty", "line_id": 9, "qty": 2}),
    steps({"tool": "set_qty", "line_id": 1, "qty": "많이"}),
    steps({"tool": "set_style", "text_scale": 0.5}),
    steps({"tool": "show", "spec": "menu_list"}),
    steps({"tool": "show", "spec": {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M012", "price": 1}]}}),
    steps({"tool": "show", "spec": {"screen": "pay_wait", "parts": [{"part": "pay_wait", "method": "card"}]}}),
    steps({"tool": "show", "spec": {"screen": "receipt", "parts": [{"part": "receipt"}]}}),
    steps({"tool": "ask_back", "question": "뭘로 드릴까요?", "answers": ["하나뿐"]}),
    steps({"tool": "start_pay", "method": "cash"}),
])
def test_nothing_the_ai_writes_can_break_the_order(bad, menu):
    table, fake = seated(menu, [bad] * CALLS, cart=[("M010", 2)])
    before, total = table.order.to_dict(), table.order.total()
    turn = table.hear("…")
    assert turn["maker"]["calls"] == CALLS and len(fake.asked) == CALLS  # 처음 한 번과 고치기 두 번
    assert table.order.to_dict() == before and table.order.total() == total and not table.order.confirmed
    assert turn["reply"] == "ask" and table.spec["screen"] == "ask" and table.shown[-1]["by"] == "fallback"
    assert all(look["pass"] for look in table.shown)


def test_what_was_added_before_the_ai_failed_stays_and_the_total_is_fresh(menu):
    half = steps({"tool": "add_item", "menu_id": "M005"}, show("M404"))
    table, _ = seated(menu, [half, "…", "…"])
    turn = table.hear("비빔밥 하나 담고 뭐 좀 보여 줘요")
    assert lines(table) == [("M005", 1)] and turn["reply"] == "done" and table.spec["screen"] == "menu_list"
    assert "합계" in table.spec["say"] and table.shown[-1]["pass"]


@pytest.mark.parametrize("code", ["offline", "slow", "busy", "used_up", "no_key", "declined", "no_answer"])
def test_when_the_ai_is_down_the_order_goes_on_with_basic_screens(code, menu):
    table, fake = seated(menu, [ModelError(code)], cart=[("M010", 1)])
    turn = table.hear("아이가 먹을 만한 거 있어요?")
    assert turn["maker"]["error"] == code and turn["maker"]["calls"] == 0 and len(fake.asked) == 1  # 끊겼으면 다시 묻지 않는다
    assert turn["reply"] == "ask" and table.spec["screen"] == "ask" and turn["error"] is None
    table.touch("answer:1")
    table.touch("confirm")
    table.touch("pay:card")
    table.present()
    assert table.order.status == PAID  # 터치와 아는 말만으로 끝까지 간다


def test_patience_stops_asking_for_fixes(menu):
    now = [0.0]

    def answer(system, text):
        now[0] += 40.0  # 답 하나에 40초
        return "…"

    table, fake = seated(menu, answer, patience=30.0, clock=lambda: now[0])
    turn = table.hear("아이가 먹을 만한 거 있어요?")
    assert len(fake.asked) == 1 and turn["maker"]["error"] == "slow" and turn["reply"] == "ask"


# 화면을 통과하는 모양으로 맞추기


def test_an_overflowing_screen_is_fitted_by_code_without_asking_again(menu):
    say = "김치찌개와 순두부찌개를 나란히 놓았어요. 견줘 보세요."  # 두 줄이 되는 말. 견주기와 함께 놓으면 넘친다
    spec = {"screen": "menu_list", "say": say, "parts": [{"part": "compare", "menu_ids": ["M010", "M011"]}]}
    table, fake = seated(menu, [steps({"tool": "show", "spec": spec})])
    turn = table.hear("김치찌개랑 순두부찌개 뭐가 달라요?")
    assert turn["maker"]["calls"] == 1 and len(fake.asked) == 1 and turn["reply"] == "show"
    assert turn["maker"]["fitted"] == ["건네는 말 뺌"] and "say" not in table.spec
    assert table.spec["parts"] == spec["parts"] and table.blocked == []  # 맞춰 보는 것은 손님에게도 기록에도 남지 않는다


def test_big_text_is_kept_as_far_as_the_screen_allows(menu):
    table, _ = seated(menu, [])
    table.hear("글씨 아주 크게요")
    table.hear("해물파전")
    part = table.spec["parts"][0]
    assert table.spec["screen"] == "menu_detail" and part["menu_id"] == "M018" and table.shown[-1]["pass"]
    assert part["desc"] is False and table.spec["style"]["text_scale"] == 1.5  # 설명을 빼고 글자는 지켰다
    assert table.log[-1]["maker"]["fitted"] == ["설명 뺌"]


def test_a_compare_that_cannot_fit_becomes_cards(menu):
    spec = {"screen": "menu_list", "parts": [{"part": "compare", "menu_ids": ["M004", "M010", "M014"]}]}
    table, _ = seated(menu, [steps({"tool": "show", "spec": spec})])
    turn = table.hear("닭갈비랑 김치찌개랑 육개장 견줘 줘요")
    assert cards(table) == ["M004", "M010", "M014"] and turn["maker"]["fitted"] == ["견주기를 메뉴 카드로 바꿈"]


def test_a_screen_wrong_for_another_reason_is_not_touched(menu):
    table, fake = seated(menu, [steps(show("M012", point_at="M013")), steps(show("M012"))])
    turn = table.hear("…")
    assert turn["maker"]["fitted"] == [] and turn["maker"]["calls"] == 2 and "point_at" in fake.asked[1][1]


# 오간 말


def test_the_answer_to_the_ais_question_goes_back_to_the_ai_with_what_was_said(menu):
    ask = steps({"tool": "ask_back", "question": "어떤 찌개로 드릴까요?", "answers": ["된장찌개", "김치찌개"]})
    table, fake = seated(menu, [ask, steps({"tool": "add_item", "menu_id": "M012"})])
    table.hear("안 매운 찌개 하나요")
    turn = table.touch("answer:0")  # "된장찌개"는 아는 말이지만, AI가 물은 것의 답이므로 AI에게 간다
    assert len(fake.asked) == 2 and lines(table) == [("M012", 1)] and table.spec["screen"] == "menu_list"
    text = fake.asked[1][1]
    assert '손님: "안 매운 찌개 하나요"' in text and "되물음: 어떤 찌개로 드릴까요? (된장찌개 / 김치찌개)" in text
    assert '"된장찌개"' in text and turn["maker"]["route"] == "new"


def test_only_the_last_few_exchanges_are_kept(menu):
    table, fake = seated(menu, lambda system, text: steps({"tool": "say", "text": "네."}))
    for n in range(6):
        table.hear(f"말 {n}번")
    text = fake.asked[-1][1]
    assert '"말 2번"' in text and '"말 4번"' in text and '"말 1번"' not in text


def test_the_next_guest_starts_with_nothing_remembered(menu):
    maker = Maker(Fake(lambda system, text: steps({"tool": "say", "text": "네."})))
    table = Table(menu, maker=maker)
    table.start()
    table.hear("땅콩 알레르기가 있어요")
    table.leave()
    table.start()
    table.hear("추천해 주세요")
    assert "땅콩" not in maker.model.asked[-1][1] and "앞서 오간 말" not in maker.model.asked[-1][1]
    other = Table(menu, maker=maker)  # 한 화면 제작을 여러 테이블이 함께 써도 섞이지 않는다
    other.start()
    other.hear("안녕하세요")
    assert "추천해 주세요" not in maker.model.asked[-1][1]


# 쪽지


def test_every_utterance_leaves_a_note_even_when_a_tool_refuses(menu):
    maker = Maker()
    table = Table(menu, maker=maker)
    table.start()
    table.hear("비빔밥 주세요")
    table.touch("cart")
    table.touch("confirm")
    table.touch("pay:card")
    turn = table.hear("식혜 하나 주세요")  # 결제 중에는 담을 수 없다. 주문이 거절한다
    assert "OrderError" in turn["error"] and turn["maker"] is None and lines(table) == [("M005", 1)]
    assert [note["route"] for note in maker.log] == ["known", "known"] and maker.log[-1]["did"] == []
    assert all(note["sec"] >= 0 for note in maker.log)


def test_stored_answers_are_counted_with_the_time_they_first_took(menu):
    class Stored(Fake):
        def ask(self, system, text):
            answer = super().ask(system, text)
            self.last = {"sec": 40.0, "hit": True}
            return answer

    table = Table(menu, maker=Maker(Stored([steps(show("M012"))])))
    table.start()
    note = table.hear("…")["maker"]
    assert note["hits"] == 1 and note["saved_sec"] == 40.0 and note["ai_sec"] == 40.0


def test_ready_uses_the_ai_only_when_a_key_is_set(monkeypatch):
    monkeypatch.delenv("EXAONE_API_KEY", raising=False)
    assert ready().model is None
    monkeypatch.setenv("EXAONE_API_KEY", "test-key-not-real")
    assert ready().model.name == "k-exaone"
    fake = Fake([])
    assert ready(fake).model is fake


def test_back_to_the_original_size_goes_all_the_way_in_one_step(menu):
    """ "원래대로"는 한 단계 줄이기가 아니다. 두 번 키운 글자도 한 번에 처음 크기가 된다."""
    table, _ = seated(menu, [])
    table.hear("글자가 너무 작아요")
    table.hear("글씨 더 크게 해 주세요")
    assert table.style["text_scale"] == 1.5
    turn = table.hear("글자 원래대로 해 주세요")
    assert turn["reply"] == "done" and table.style["text_scale"] == 1.0 and turn["maker"]["route"] == "known"
    again = table.hear("글씨 크기 처음처럼 돌려 주세요")
    assert again["reply"] == "say" and "처음 크기" in table.spec["say"] and table.style["text_scale"] == 1.0
    assert table.hear("처음으로")["screen"] == "menu_list"  # 이 말은 첫 화면으로 가자는 말로 남는다


def test_smaller_still_goes_one_step(menu):
    table, _ = seated(menu, [])
    table.hear("글자가 너무 작아요")
    table.hear("글씨 더 크게 해 주세요")
    table.hear("글씨 좀 작게 해 주세요")
    assert table.style["text_scale"] == 1.2
