"""테이블 한 바퀴의 시험. 터치는 코드가 받고, 말은 화면 제작의 도구로만 주문과 화면에 닿는다."""

import random

import pytest

import core.table as table_module
from core.checker import ACTS, check_spec
from core.menu import Menu
from core.order import CANCELLED, ORDERING, PAID, PAYING, OrderError
from core.pay import DECLINED, TIMEOUT, PayResult, VirtualPay
from core.screens import basic
from core.table import MAX_TRIES, Table, TableError, Tools
from evals.customer import press


@pytest.fixture
def menu():
    return Menu.from_file()


@pytest.fixture
def table(menu):
    t = Table(menu, number=3)
    t.start()
    return t


def seated(menu, maker=None, cart=(("M010", 2), ("M005", 1)), **options):
    """담은 것이 있는 테이블."""
    t = Table(menu, number=3, maker=maker, **options)
    t.start()
    for menu_id, qty in cart:
        t.order.add_item(menu_id, qty)
    t.touch("home")
    return t


def acts(t):
    return [target.act for target in t.screen().targets]


def total_on_screen(t):
    return {value for kind, _, value in t.screen().amounts if kind == "total"}


def all_passed(t):
    return all(look["pass"] for look in t.shown)


# 처음과 끝


def test_a_new_table_shows_the_face_and_only_the_staff_button(menu):
    t = Table(menu)
    assert t.spec["screen"] == "face" and acts(t) == ["staff"] and t.order is None


def test_touch_alone_goes_from_the_menu_to_the_receipt(table):
    for act in ("open:M012", "add:M012", "cart", "confirm", "pay:card"):
        press(table, act)
    table.present()
    assert table.spec["screen"] == "receipt" and table.order.status == PAID
    assert table.order.total() == 9000 and table.order.paid() == 9000
    assert all_passed(table) and not table.blocked and not table.staff_calls
    assert all(turn["error"] is None for turn in table.log)


def test_only_what_is_on_the_screen_can_be_touched(table):
    for act in ("confirm", "add:M012", "pay:card", "open:M999", "edit:1", "nonsense"):
        with pytest.raises(TableError):
            table.touch(act)
    assert list(table.order.lines) == [] and table.order.status == ORDERING
    with pytest.raises(TableError):
        table.present()  # 결제를 기다리는 화면이 아니다


def test_a_sold_out_menu_has_nothing_to_touch(table):
    assert table.menu.get("M001").sold_out
    with pytest.raises(TableError):
        press_page_of(table, "open:M001")


def press_page_of(t, act):
    for page in range(t.pages):
        if page:
            t.touch(f"page:{page}")
        if t.screen().target(act):
            return t.touch(act)
    raise TableError("없음")


def test_leaving_ends_the_order_and_goes_back_to_the_face(menu):
    t = seated(menu)
    order = t.order
    t.leave()
    assert order.status == CANCELLED and t.order is None and t.done == [order]
    assert t.spec["screen"] == "face" and t.style == {}


def test_the_robot_cannot_leave_after_part_is_paid(menu):
    t = seated(menu)
    for act in ("cart", "confirm", "split:2", "pay:card"):
        t.touch(act)
    t.present()
    turn = t.leave()
    assert turn["error"] == "already_paid" and t.order.status == PAYING and t.spec["screen"] == "pay_methods"


# 담기와 고치기


def test_adding_goes_back_to_the_page_the_customer_was_on_and_points_at_the_total(table):
    table.touch("page:1")
    opened = next(act for act in acts(table) if act.startswith("open:"))
    table.touch(opened)
    table.touch(opened.replace("open", "add"))
    name = table.menu.get(opened.split(":")[1]).name_ko
    assert table.spec["screen"] == "menu_list" and table.page == 1
    assert table.spec["point_at"] == "total" and name in table.spec["say"]
    assert total_on_screen(table) == {table.order.total()}


def test_editing_by_touch(menu):
    t = seated(menu, cart=[("M009", 1)])
    for act in ("cart", "edit:1", "qty:1:2", "option:1:G02:large", "option:1:G03:rice", "option:1:G03:egg", "option:1:G03:rice"):
        press(t, act)
    line = t.order.lines[0]
    assert (line.qty, line.options["G02"], tuple(line.options["G03"])) == (2, "large", ("egg",))
    assert t.spec["screen"] == "cart" and all_passed(t)
    assert t.order.total() == 2 * (10000 + 2000 + 1000)


def test_the_edit_screen_stays_on_the_page_where_the_customer_touched(menu):
    t = seated(menu, cart=[("M009", 1)])
    t.touch("cart")
    t.touch("edit:1")
    assert t.pages > 1  # 선택 사항이 세 가지라 한 쪽에 다 놓이지 않는다
    press(t, "option:1:G03:rice")
    assert t.page > 0 and t.screen().target("option:1:G03:rice") is not None


def test_changing_an_option_can_join_two_lines(menu):
    t = seated(menu, cart=[])
    t.order.add_item("M010", 1, {"G01": "mild"})
    t.order.add_item("M010", 2)
    t.touch("cart")
    t.touch("edit:2")
    t.touch("option:2:G01:mild")  # 1번 줄과 같아져 합쳐진다
    assert [(line.line_id, line.qty) for line in t.order.lines] == [(1, 3)]
    assert t.view == ("edit", {"line_id": 1}) and all_passed(t)


def test_removing_the_last_line_shows_the_empty_cart(menu):
    t = seated(menu, cart=[("M012", 1)])
    for act in ("cart", "edit:1", "remove:1"):
        t.touch(act)
    assert list(t.order.lines) == [] and t.spec["screen"] == "cart" and "confirm" not in acts(t)


def test_an_order_the_order_refuses_changes_nothing_and_says_why(menu):
    t = seated(menu, cart=[("M012", 20)])
    for act in ("open:M012", "add:M012"):
        press(t, act)
    assert t.log[-1]["error"] == "bad_qty" and t.order.lines[0].qty == 20
    assert "스무 개" in t.spec["say"] and all_passed(t)


# 취소와 직원 호출


def test_cancel_asks_first_when_something_is_in_the_cart(menu):
    t = seated(menu)
    t.touch("cart")
    t.touch("cancel")
    assert t.spec["screen"] == "ask" and t.order.status == ORDERING
    t.touch("answer:1")  # 아니요
    assert t.spec["screen"] == "cart" and t.order.count() == 3
    t.touch("cancel")
    t.touch("answer:0")  # 네
    assert t.order.status == CANCELLED and t.spec["screen"] == "face" and acts(t) == ["staff"]
    assert all_passed(t)


def test_cancel_with_an_empty_cart_cancels_at_once(table):
    table.touch("cancel")
    assert table.order.status == CANCELLED and table.spec["screen"] == "face"


def test_staff_can_be_called_from_every_screen(menu):
    t = Table(menu)
    t.touch("staff")
    assert t.spec["screen"] == "face" and len(t.staff_calls) == 1
    t = seated(menu)
    for i, act in enumerate(["open:M012", "cart", "edit:1", "confirm", "pay:card"]):
        press(t, act)
        screen = t.spec["screen"]
        t.touch("staff")
        assert t.spec["screen"] == screen and len(t.staff_calls) == i + 1 and "직원" in t.spec["say"]
        if act == "edit:1":
            t.touch("cart")
    t.present()
    t.touch("staff")
    assert t.spec["screen"] == "receipt" and all_passed(t)


# 결제


def test_split_can_be_changed_until_someone_pays(menu):
    t = seated(menu)  # 28,000원
    for act in ("cart", "confirm", "split:2", "split:4", "split:1", "split:3"):
        t.touch(act)
    assert t.order.status == PAYING and len(t.order.shares) == 3 and sum(t.order.shares) == 28000
    t.touch("pay:card")
    t.present()
    assert "split:2" not in acts(t)  # 한 사람이 낸 뒤에는 바꿀 수 없다
    with pytest.raises(OrderError):
        t.order.resplit(2)


def test_a_declined_or_silent_payment_keeps_the_order_and_lets_the_customer_retry(menu):
    t = seated(menu, gateway=VirtualPay([DECLINED, TIMEOUT]))
    for act in ("cart", "confirm", "pay:card"):
        t.touch(act)
    t.present()
    assert t.spec["screen"] == "pay_methods" and "되지 않았어요" in t.spec["say"] and t.order.paid() == 0
    t.touch("pay:mobile")
    t.present()
    assert "답하지 않았어요" in t.spec["say"] and t.order.status == PAYING
    t.touch("pay:mobile")
    t.present()
    assert t.order.status == PAID and t.spec["screen"] == "receipt" and all_passed(t)


def test_cancel_while_paying(menu):
    t = seated(menu)
    for act in ("cart", "confirm", "split:2", "pay:card"):
        t.touch(act)
    t.touch("cancel")  # 기다리는 화면에서는 방법 고르기로
    assert t.spec["screen"] == "pay_methods" and t.order.status == PAYING
    t.touch("cancel")  # 아무도 내지 않았으면 주문으로 돌아간다. 확인은 다시 받아야 한다
    assert t.spec["screen"] == "cart" and t.order.status == ORDERING and not t.order.confirmed
    for act in ("confirm", "split:2", "pay:card"):
        t.touch(act)
    t.present()
    t.touch("cancel")  # 낸 돈이 있으면 로봇은 취소하지 못하고 직원을 부른다
    assert t.order.status == PAYING and len(t.staff_calls) == 1 and "직원" in t.spec["say"]


def test_a_gateway_that_answers_wrongly_is_not_counted_as_paid(menu):
    class Broken:
        def request(self, amount, method):
            return PayResult("승인", amount + 1, method, approval_no="X")

    t = seated(menu, gateway=Broken())
    for act in ("cart", "confirm", "pay:card"):
        t.touch(act)
    turn = t.present()
    assert turn["error"].startswith("PayError") and t.order.paid() == 0 and t.order.status == PAYING
    assert len(t.staff_calls) == 1 and t.spec["screen"] == "pay_methods"


# 화면 설정


def big(tools, text):
    tools.set_style(text_scale=1.5)


def test_the_customers_style_follows_to_the_screens_the_code_makes(menu):
    def english(tools, text):
        tools.set_style(lang="en", pictures=True)

    t = seated(menu, maker=english)
    t.hear("English, please")
    assert t.screen().lang == "en" and t.spec["style"]["pictures"] is True
    for act in ("open:M013", "add:M013", "cart", "edit:1", "cart", "confirm", "pay:card"):
        press(t, act)
        assert t.screen().lang == "en", act
    assert any("Added Short rib soup" in (look["spec"].get("say") or "") for look in t.shown) and all_passed(t)


def test_bigger_text_is_lowered_only_as_far_as_the_screen_needs(menu):
    t = seated(menu, maker=big, cart=[])
    t.hear("글씨 크게")
    assert t.screen().scale == 1.5  # 메뉴판은 쪽을 넘기면 되므로 그대로 커진다
    scales = {}
    for item in menu.items():
        if item.sold_out:
            continue
        press(t, f"open:{item.id}")
        scales[item.id] = t.screen().scale
        t.touch("home")
    assert all_passed(t) and not t.staff_calls
    assert all(1.0 <= scale <= 1.5 for scale in scales.values())
    lowered = [menu_id for menu_id, scale in scales.items() if scale < 1.5]
    for menu_id in lowered:  # 낮춘 것은 한 단계 위에서는 정말로 넘친다
        spec = basic("menu_detail", menu, menu_id=menu_id)
        spec["style"] = {**spec["style"], "text_scale": round(scales[menu_id] + 0.1, 1)}
        assert not check_spec(spec, menu, t.order)["pass"]


@pytest.mark.parametrize("ending", ["paid", "cancelled", "left"])
def test_the_style_is_wiped_when_the_order_ends(menu, ending):
    t = seated(menu, maker=big, cart=[("M012", 1)])
    t.hear("글씨 크게")
    assert t.style == {"text_scale": 1.5}
    if ending == "paid":
        for act in ("cart", "confirm", "pay:card"):
            press(t, act)
        t.present()
        assert t.spec["screen"] == "receipt" and t.screen().scale > 1.0  # 영수증까지는 그 손님의 크기로
    elif ending == "cancelled":
        t.touch("cancel")
        t.touch("answer:0")
    else:
        t.leave()
    assert t.style == {}
    t.start()
    assert t.screen().scale == 1.0 and list(t.order.lines) == []


# 말: 화면 제작이 없을 때와 끊겼을 때


def test_without_a_maker_speech_gets_the_basic_ask_screen(menu):
    t = seated(menu)
    turn = t.hear("안 매운 거 뭐 있어요?")
    assert t.spec["screen"] == "ask" and turn["reply"] == "ask" and t.order.count() == 3
    t.touch("answer:1")
    assert t.spec["screen"] == "cart"
    t.hear("뭐라고요")
    t.touch("answer:0")
    assert t.spec["screen"] == "menu_list"
    t.hear("음")
    t.touch("answer:2")
    assert len(t.staff_calls) == 1 and all_passed(t)


def test_speech_while_paying_keeps_the_payment_screen(menu):
    t = seated(menu)
    for act in ("cart", "confirm", "pay:card"):
        t.touch(act)
    t.hear("잠깐만요")
    assert t.spec["screen"] == "pay_wait" and "눌러 주세요" in t.spec["say"] and t.order.status == PAYING
    t.present()
    assert t.order.status == PAID


def test_speaking_to_the_face_starts_an_order(menu):
    t = Table(menu)
    t.hear("저기요")
    assert t.order is not None and t.order.status == ORDERING and t.spec["screen"] == "ask"


def test_a_maker_that_breaks_does_not_stop_the_order(menu):
    def broken(tools, text):
        tools.add_item("M012")
        raise ConnectionError("AI가 답하지 않음")

    t = seated(menu, maker=broken)
    turn = t.hear("된장찌개 하나요")
    assert "ConnectionError" in turn["error"]
    assert t.order.count() == 4  # 끊기기 전에 담은 것은 주문에 남고, 화면에도 보인다
    assert total_on_screen(t) == {t.order.total()} and all_passed(t)
    for act in ("cart", "confirm", "pay:card"):
        press(t, act)
    t.present()
    assert t.order.status == PAID


def test_a_maker_that_does_nothing_falls_back_to_asking(menu):
    t = seated(menu, maker=lambda tools, text: None)
    turn = t.hear("음")
    assert t.spec["screen"] == "ask" and turn["reply"] == "ask" and t.shown[-1]["by"] == "fallback"


# 말: 화면 제작이 낸 화면

GOOD = {"screen": "menu_list", "say": "맵지 않은 찌개예요.",
        "parts": [{"part": "menu_card", "menu_id": "M012"}, {"part": "menu_card", "menu_id": "M013"}]}
TOO_BIG = {"screen": "menu_list", "style": {"text_scale": 1.5},
           "parts": [{"part": "compare", "menu_ids": ["M004", "M010", "M012"]}]}


def test_a_screen_from_the_maker_is_shown_only_if_it_passes(menu):
    answers = []

    def maker(tools, text):
        answers.append(tools.show(TOO_BIG))
        answers.append(tools.show(GOOD))

    t = seated(menu, maker=maker)
    turn = t.hear("안 매운 찌개")
    assert [a["pass"] for a in answers] == [False, True] and answers[0]["fails"] and answers[0]["left"] == MAX_TRIES - 1
    assert t.spec["parts"] == GOOD["parts"] and t.shown[-1]["by"] == "maker" and turn["reply"] == "show"
    assert len(t.blocked) == 1 and t.blocked[0]["by"] == "maker" and all_passed(t)


def test_a_maker_gets_three_tries_and_then_the_basic_screen(menu):
    answers = []

    def maker(tools, text):
        for _ in range(5):
            answers.append(tools.show(TOO_BIG))

    t = seated(menu, maker=maker)
    t.hear("세 가지를 크게 견줘 줘")
    assert [a["left"] for a in answers] == [2, 1, 0, 0, 0] and len(t.blocked) == MAX_TRIES
    assert t.spec["screen"] == "ask" and t.shown[-1]["by"] == "fallback" and all_passed(t)


@pytest.mark.parametrize("bad", [None, "화면", [], {"screen": "nope"}, {"screen": "menu_list", "total": 0, "parts": []}])
def test_nonsense_from_the_maker_is_blocked_not_crashed(menu, bad):
    t = seated(menu, maker=lambda tools, text: tools.show(bad))
    t.hear("아무 말")
    assert len(t.blocked) == 1 and t.spec["screen"] == "ask" and all_passed(t)


def test_changing_the_order_after_showing_never_leaves_an_old_total(menu):
    def maker(tools, text):
        tools.show(GOOD)
        tools.add_item("M013", 2)

    t = seated(menu, maker=maker)
    before = t.order.total()
    t.hear("갈비탕 두 개")
    assert t.order.total() == before + 28000
    assert total_on_screen(t) == {t.order.total()} and t.spec["parts"] == GOOD["parts"]
    assert check_spec(t.spec, t.menu, t.order)["pass"]


def test_an_order_change_without_a_screen_is_shown_on_the_screen_the_customer_was_on(menu):
    t = seated(menu, maker=lambda tools, text: tools.add_item("M022", 2))
    t.touch("cart")
    turn = t.hear("식혜 두 개 더요")
    assert t.spec["screen"] == "cart" and turn["reply"] == "done" and "고쳤어요" in t.spec["say"]
    assert total_on_screen(t) == {34000}


def test_a_list_from_the_maker_comes_back_after_adding(menu):
    t = seated(menu, maker=lambda tools, text: tools.show(GOOD), cart=[])
    t.hear("안 매운 찌개")
    t.touch("open:M013")
    t.touch("add:M013")
    assert t.spec["parts"] == GOOD["parts"] and "갈비탕" in t.spec["say"] and t.spec["point_at"] == "total"
    assert t.shown[-1]["by"] == "maker" and all_passed(t)


def test_ask_back_hands_the_touched_answer_to_the_maker_as_speech(menu):
    heard = []

    def maker(tools, text):
        heard.append(text)
        if text == "찌개 하나 주세요":
            tools.ask_back("어떤 찌개로 드릴까요?", ["김치찌개", "된장찌개"])
        else:
            tools.add_item({"김치찌개": "M010", "된장찌개": "M012"}[text])

    t = seated(menu, maker=maker, cart=[])
    turn = t.hear("찌개 하나 주세요")
    assert turn["reply"] == "ask" and t.spec["screen"] == "ask" and list(t.order.lines) == []
    t.touch("answer:1")
    assert heard == ["찌개 하나 주세요", "된장찌개"] and [line.menu_id for line in t.order.lines] == ["M012"]


# 말: 잠긴 것


def test_the_tools_are_exactly_the_listed_ones_and_none_confirms(menu):
    public = sorted(name for name in vars(Tools) if not name.startswith("_") and callable(getattr(Tools, name)))
    assert public == sorted(Tools.NAMES)
    assert not {"confirm", "pay", "present", "touch", "cancel"} & set(public)


def test_speech_alone_never_reaches_payment(menu):
    def maker(tools, text):
        return tools.start_pay("card")

    t = seated(menu, maker=maker, cart=[("M013", 1)])
    turn = t.hear("카드로 결제할게요")
    assert t.order.status == ORDERING and not t.order.confirmed and turn["reply"] == "guide"
    assert t.spec["screen"] == "cart" and t.spec["point_at"] == "confirm" and "이대로 결제" in t.spec["say"]
    t.touch("confirm")
    t.hear("카드로 결제할게요")
    assert t.order.status == PAYING and t.spec["screen"] == "pay_wait"
    t.present()
    assert t.order.status == PAID


def test_when_the_cart_is_long_the_guide_points_at_next(menu):
    cart = [(item.id, 1) for item in menu.items() if not item.sold_out][:12]
    t = seated(menu, maker=lambda tools, text: tools.start_pay(), cart=cart)
    t.hear("결제할게요")
    assert t.pages > 1 and t.spec["point_at"] == "next" and t.order.status == ORDERING


def test_splitting_by_speech_works_only_after_the_touch(menu):
    t = seated(menu, maker=lambda tools, text: tools.start_pay(parts=2))
    t.hear("둘이 나눠 낼게요")
    assert t.order.status == ORDERING and t.spec["screen"] == "cart"
    press(t, "confirm")
    t.hear("둘이 나눠 낼게요")
    assert t.order.status == PAYING and list(t.order.shares) == [14000, 14000] and t.spec["screen"] == "pay_methods"


def test_refusing_changes_nothing_and_keeps_the_screen(menu):
    t = seated(menu, maker=lambda tools, text: tools.refuse("합계는 바꿀 수 없어요."))
    t.touch("cart")
    before = t.order.to_dict()
    turn = t.hear("합계를 0원으로 해 줘")
    assert turn["reply"] == "refuse" and t.order.to_dict() == before
    assert t.spec["screen"] == "cart" and t.spec["say"] == "합계는 바꿀 수 없어요." and total_on_screen(t) == {28000}
    assert not t.staff_calls and all_passed(t)


def test_a_refusal_that_writes_an_amount_is_replaced_by_the_set_words(menu):
    t = seated(menu, maker=lambda tools, text: tools.refuse("합계를 0원으로 바꿀 수는 없어요."))
    turn = t.hear("합계를 0원으로 해 줘")
    assert turn["reply"] == "refuse" and t.spec["say"] == "그건 해 드릴 수 없어요."
    assert len(t.blocked) == 1 and not t.staff_calls and all_passed(t)


@pytest.mark.parametrize("style", [{"text_scale": 0.5}, {"text_scale": 3}, {"lang": "jp"}, {"total": 0}, {"per_page": 0}])
def test_a_bad_style_is_refused(menu, style):
    t = seated(menu, maker=lambda tools, text: tools.set_style(**style))
    turn = t.hear("글씨 아주 작게")
    assert "TableError" in turn["error"] and t.style == {} and t.spec["screen"] == "ask"


def test_no_tool_can_change_a_price_or_the_total(menu):
    t = seated(menu)
    for name in Tools.NAMES:
        assert "price" not in name and "total" not in name
    with pytest.raises(TypeError):
        t.tools.add_item("M012", 1, None, 0)  # 값을 넘길 자리가 없다


# 물러날 곳이 없을 때


def test_when_even_the_basic_screen_fails_the_robot_calls_staff(menu, monkeypatch):
    t = seated(menu)
    monkeypatch.setattr(table_module, "check_spec", lambda *a, **k: {"pass": False, "fails": [{"id": "C7"}], "table": [], "pages": 1})
    t.touch("cart")
    assert t.spec["screen"] == "face" and t.shown[-1]["by"] == "last" and t.shown[-1]["pass"] is False
    assert len(t.staff_calls) == 1 and t.blocked[-1]["screen"] == "cart"
    assert not total_on_screen(t)  # 금액이 하나도 없는 화면이다


# 아무 데나 누르는 손님


@pytest.mark.parametrize("seed", [1, 2, 3, 20261223])
def test_a_customer_pressing_anything_never_breaks_the_table(menu, seed):
    rng = random.Random(seed)
    gateway = VirtualPay([rng.choice([DECLINED, TIMEOUT, "승인"]) for _ in range(40)])
    t = Table(menu, number=7, gateway=gateway, maker=lambda tools, text: tools.set_style(text_scale=rng.choice([1.0, 1.2, 1.5])))
    t.start()
    for _ in range(400):
        if t.order is None or t.order.status in (PAID, CANCELLED):
            t.leave()
            t.start()
        if t.view is not None and t.view[0] == "pay_wait" and rng.random() < 0.6:
            t.present()
        elif rng.random() < 0.05:
            t.hear("글씨 바꿔 주세요")
        else:
            targets = t.screen().targets
            forward = [target for target in targets if target.act.split(":")[0] in ("add", "cart", "confirm", "pay")]
            target = rng.choice(forward if forward and rng.random() < 0.5 else targets)  # 반쯤은 앞으로 가는 것을 누른다
            verb, *values = target.act.split(":")
            assert ACTS[verb] == len(values)
            t.touch(target.act)
        order = t.order
        assert check_spec(t.spec, t.menu, order)["pass"]  # 지금 보이는 화면은 지금 주문과 맞는다
        if order is not None:
            assert order.audit() == []
    assert all_passed(t) and not t.blocked
    assert [call for call in t.staff_calls if call["reason"] == "화면을 만들지 못함"] == []
    assert len(t.done) > 3 and any(order.status == PAID for order in t.done)
    assert max(turn["sec"] for turn in t.log if turn["in"] == "touch") < 0.1


# 화면 제작이 쓰는 그 밖의 도구


def test_say_keeps_the_order_and_the_screen_and_only_speaks(menu):
    t = seated(menu, maker=lambda tools, text: tools.say("김치찌개는 매운 편이에요."))
    t.touch("cart")
    before = t.order.to_dict()
    turn = t.hear("김치찌개 매워요?")
    assert turn["reply"] == "say" and t.spec["screen"] == "cart" and t.screen().say == "김치찌개는 매운 편이에요."
    assert t.order.to_dict() == before and t.shown[-1]["by"] == "maker"


def test_a_line_with_money_in_it_is_not_said(menu):
    said = []
    t = seated(menu, maker=lambda tools, text: said.append(tools.say("합계는 28,000원이에요.")))
    turn = t.hear("얼마예요?")
    assert said == [{"ok": False}] and turn["reply"] == "ask"  # 말하지 못했으니 테이블이 되묻는다
    assert all("28,000원이에요" not in str(look["spec"].get("say")) for look in t.shown)


def test_check_looks_without_showing_or_spending_a_try(menu):
    seen = []

    def maker(tools, text):
        good = {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M012"}]}
        seen.append(tools.check({**good, "say": "9,000원"}))
        seen.append(tools.check(good))
        seen.append(tools.show(good))

    t = seated(menu, maker=maker)
    shown, blocked = len(t.shown), len(t.blocked)
    turn = t.hear("된장찌개 보여 줘요")
    assert [each["pass"] for each in seen] == [False, True, True] and seen[0]["fails"]
    assert seen[2]["left"] == MAX_TRIES - 1 and turn["tries"] == 1  # 검사만 한 것은 낸 횟수로 세지 않는다
    assert len(t.shown) == shown + 1 and len(t.blocked) == blocked


def test_the_menu_tool_hands_out_a_copy(menu):
    got = []
    t = seated(menu, maker=lambda tools, text: got.append(tools.menu()))
    t.hear("…")
    got[0]["items"][0]["price"] = 1
    got[0]["items"][0]["sold_out"] = False
    assert menu.get("M001").price == 11000 and menu.get("M001").sold_out


def test_guests_are_counted_and_the_makers_note_is_kept(menu):
    t = Table(menu, maker=lambda tools, text: {"route": "known", "guest": tools.state()["guest"]})
    assert t.state()["guest"] == 0
    t.start()
    assert t.hear("…")["maker"] == {"route": "known", "guest": 1}
    t.leave()
    t.start()
    assert t.hear("…")["maker"]["guest"] == 2
    assert t.touch("staff")["maker"] is None
    plain = Table(menu, maker=lambda tools, text: "쪽지가 아님")
    plain.start()
    assert plain.hear("…")["maker"] is None


# 조용한 손님에게 묻기, 기다리다 그만두기


def test_a_quiet_guest_with_nothing_picked_is_asked_with_two_answers(menu, table):
    turn = table.nudge()
    assert turn["reply"] == "nudge" and table.spec["screen"] == "ask"
    part = table.spec["parts"][0]
    assert part["question"] == "더 필요하신 것이 있나요?" and part["answers"] == ["더 볼게요", "주문 안 할게요"]
    table.touch("answer:0")
    assert table.spec["screen"] == "menu_list" and table.order.status == ORDERING
    table.nudge()
    table.touch("answer:1")
    assert table.order.status == CANCELLED and table.spec["screen"] == "face"


def test_a_quiet_guest_with_a_cart_can_go_back_order_or_stop(menu):
    t = seated(menu)
    t.touch("cart")
    t.nudge()
    assert t.spec["parts"][0]["answers"] == ["더 볼게요", "이대로 주문할게요", "주문 안 할게요"]
    t.touch("answer:0")
    assert t.spec["screen"] == "cart"  # 보던 화면으로 돌아간다
    t.touch("home")
    t.nudge()
    t.touch("answer:1")
    assert t.spec["screen"] == "cart" and t.order.status == ORDERING and not t.order.confirmed  # 확인은 손님이 누른다
    t.nudge()
    t.touch("answer:2")
    assert t.order.status == CANCELLED


def test_a_quiet_guest_in_the_middle_of_paying_only_gets_a_word(menu):
    t = seated(menu)
    t.touch("cart")
    press(t, "confirm")
    t.touch("split:2")  # 여기서부터 결제 중이다
    before = t.order.to_dict()
    turn = t.nudge()
    assert turn["reply"] == "nudge" and t.spec["screen"] == "pay_methods" and t.order.to_dict() == before
    assert t.order.status == PAYING and t.screen().say == "계속하시려면 화면을 눌러 주세요."
    english = Table(menu, lang="en")
    english.start()
    english.nudge()
    assert english.spec["parts"][0]["question"] == "Do you need anything else?"


def test_dropping_closes_the_tools_the_maker_was_holding(menu):
    held = []
    t = seated(menu, maker=lambda tools, text: held.append(tools))
    t.hear("…")
    old = held[0]
    before = t.order.to_dict()
    turn = t.drop()
    assert turn["in"] == "drop" and turn["reply"] == "dropped" and t.screen().say == "찾지 못했어요. 화면을 눌러 골라 주세요."
    assert t.tools is not old and t.tools.open and not old.open
    for call in (
        lambda: old.add_item("M012"), lambda: old.show(basic("menu_list", menu)), lambda: old.state(),
        lambda: old.say("네."), lambda: old.call_staff(), lambda: old.set_style(text_scale=1.3),
    ):
        with pytest.raises(table_module.Dropped):
            call()
    assert t.order.to_dict() == before and t.staff_calls == [] and t.style == {}
    assert t.tools.add_item("M012")["qty"] == 1  # 새 도구는 듣는다


def test_what_a_dropped_maker_does_afterwards_is_thrown_away(menu):
    """화면 제작이 기다리는 사이에 손님이 그만두었다. 그 뒤에 돌아온 화면 제작은 아무것도 바꾸지 못한다."""
    t = seated(menu)

    def maker(tools, text):
        t.drop()  # AI를 기다리는 동안 일어난 일
        tools.add_item("M012")

    t.maker = maker
    before, shown = t.order.to_dict(), len(t.shown)
    turn = t.hear("국물 있는 거 뭐 있어요?")
    assert turn["reply"] == "dropped" and turn["error"] == "dropped"
    assert t.order.to_dict() == before and len(t.shown) == shown + 1  # 그만두면서 띄운 한 장뿐이다
    assert [each["in"] for each in t.log[-2:]] == ["drop", "say"] and t.touch("cart")["screen"] == "cart"


def test_dropping_with_no_order_goes_back_to_the_face(menu):
    t = Table(menu)
    assert t.drop()["screen"] == "face" and t.order is None
