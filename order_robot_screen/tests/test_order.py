"""주문 상태 시험. 담기, 빼기, 고치기, 합계, 그리고 결제 전 확인."""

import pytest

from core.menu import Menu
from core.order import MAX_QTY, ORDERING, TOUCH, VOICE, Order, OrderError


@pytest.fixture
def menu():
    return Menu.from_file()


@pytest.fixture
def order(menu):
    return Order(menu, table=3)


def refused(action, *args, **kwargs):
    """거절돼야 한다. 거절한 까닭의 종류를 돌려준다."""
    with pytest.raises(OrderError) as caught:
        action(*args, **kwargs)
    return caught.value.code


# 담기와 합계


def test_add_and_total(order):
    order.add_item("M012")  # 된장찌개 9,000
    order.add_item("M007", qty=2)  # 불고기덮밥 11,000
    assert order.total() == 31000
    assert order.count() == 3
    assert order.status == ORDERING


def test_same_item_becomes_one_line(order):
    order.add_item("M012")
    line = order.add_item("M012", qty=2)
    assert len(order.lines) == 1 and line.qty == 3
    assert order.total() == 27000


def test_options_are_filled_with_defaults(order):
    line = order.add_item("M010")  # 김치찌개: 맵기, 곁들이기
    assert line.options == {"G01": "normal", "G03": ()}
    assert order.option_text(line) == []


def test_options_change_the_price(order):
    line = order.add_item("M007", options={"G02": "large", "G03": ["egg", "rice"]})
    assert line.options == {"G02": "large", "G03": ("rice", "egg")}  # 메뉴판의 순서로 정리됨
    assert order.unit_price(line) == 11000 + 2000 + 1000 + 1000
    assert order.option_text(line) == ["곱빼기", "공깃밥", "계란프라이"]
    assert order.option_text(line, "en") == ["Large", "Bowl of rice", "Fried egg"]


def test_different_options_are_different_lines(order):
    order.add_item("M010")
    order.add_item("M010", options={"G01": "mild"})
    assert [line.qty for line in order.lines] == [1, 1]


def test_option_adds_its_allergen(order):
    plain = order.add_item("M021")  # 계란말이
    cheese = order.add_item("M021", options={"G04": "cheese"})
    assert order.line_allergens(plain) == ["알류"]
    assert order.line_allergens(cheese) == ["알류", "우유"]


# 빼기와 고치기


def test_remove_some_or_all(order):
    line = order.add_item("M012", qty=3)
    assert order.remove_item(line.line_id, qty=1) == 1
    assert order.line(line.line_id).qty == 2
    assert order.remove_item(line.line_id, qty=5) == 2  # 있는 만큼만 빠짐
    assert order.lines == () and order.total() == 0


def test_remove_whole_line(order):
    line = order.add_item("M012", qty=3)
    other = order.add_item("M007")
    assert order.remove_item(line.line_id) == 3
    assert order.lines == (other,)


def test_set_qty(order):
    line = order.add_item("M012")
    order.set_qty(line.line_id, 4)
    assert order.total() == 36000


def test_set_option(order):
    line = order.add_item("M010")
    order.set_option(line.line_id, "G01", "hot")
    order.set_option(line.line_id, "G03", "rice")
    assert order.option_text(order.line(line.line_id)) == ["더 맵게", "공깃밥"]
    assert order.total() == 10000
    order.set_option(line.line_id, "G03", [])
    assert order.total() == 9000


def test_set_option_joins_lines_that_become_the_same(order):
    order.add_item("M010", qty=2)
    mild = order.add_item("M010", options={"G01": "mild"})
    joined = order.set_option(mild.line_id, "G01", "normal")
    assert len(order.lines) == 1 and joined.qty == 3


def test_clear(order):
    order.add_item("M012")
    order.clear()
    assert order.lines == () and order.total() == 0


# 거절


def test_unknown_and_sold_out(order):
    assert refused(order.add_item, "M999") == "unknown_menu"
    assert refused(order.add_item, "M001") == "sold_out"  # 제육볶음은 품절
    assert order.lines == ()


@pytest.mark.parametrize("qty", [0, -1, MAX_QTY + 1, 1.5, True, "2", None])
def test_bad_qty(order, qty):
    assert refused(order.add_item, "M012", qty=qty) == "bad_qty"
    assert order.lines == ()


def test_qty_limit_counts_what_is_already_there(order):
    line = order.add_item("M012", qty=MAX_QTY)
    assert refused(order.add_item, "M012") == "bad_qty"
    assert refused(order.set_qty, line.line_id, MAX_QTY + 1) == "bad_qty"
    assert order.line(line.line_id).qty == MAX_QTY


@pytest.mark.parametrize(
    "options",
    [
        {"G02": "large"},  # 된장찌개에는 양 선택이 없음
        {"G03": "cheese"},  # 곁들이기에 없는 것
        {"G03": 3},
        {"G99": "x"},
    ],
)
def test_bad_option(order, options):
    assert refused(order.add_item, "M012", options=options) == "bad_option"
    assert order.lines == ()


def test_only_one_spice_level(order):
    assert refused(order.add_item, "M010", options={"G01": ["mild", "hot"]}) == "bad_option"


def test_missing_line(order):
    assert refused(order.remove_item, 7) == "no_line"
    assert refused(order.set_option, 7, "G01", "mild") == "no_line"


# 내보내기


def test_to_dict(order):
    order.add_item("M010", qty=2, options={"G01": "mild", "G03": "rice"})
    state = order.to_dict()
    assert state["lines"] == [
        {
            "line_id": 1, "menu_id": "M010", "name": "김치찌개", "qty": 2,
            "options": {"G01": "mild", "G03": ["rice"]}, "option_text": ["덜 맵게", "공깃밥"],
            "unit_price": 10000, "line_total": 20000, "allergens": ["대두", "새우", "돼지고기"],
        }
    ]
    assert (state["table"], state["status"], state["count"], state["total"]) == (3, "주문 중", 2, 20000)
    assert order.to_dict("en")["lines"][0]["name"] == "Kimchi stew"


def test_changing_the_dict_does_not_change_the_order(order):
    order.add_item("M012")
    state = order.to_dict()
    state["total"] = 0
    state["lines"][0]["unit_price"] = 0
    state["lines"].clear()
    assert order.total() == 9000 and len(order.lines) == 1


# 결제 전 확인


def test_voice_alone_cannot_confirm(order):
    order.add_item("M012")
    assert refused(order.confirm, VOICE) == "need_touch"
    assert not order.confirmed


def test_touch_confirms_and_returns_the_total(order):
    order.add_item("M012", qty=2)
    assert order.confirm(TOUCH) == 18000
    assert order.confirmed


def test_nothing_to_confirm(order):
    assert refused(order.confirm, TOUCH) == "empty"


def test_cannot_pay_before_confirming(order):
    order.add_item("M012")
    assert refused(order.start_pay) == "need_confirm"
    assert order.status == ORDERING


@pytest.mark.parametrize(
    "change",
    [
        lambda order, line: order.add_item("M007"),
        lambda order, line: order.set_qty(line.line_id, 2),
        lambda order, line: order.set_option(line.line_id, "G03", "rice"),
        lambda order, line: order.remove_item(line.line_id, qty=1),
        lambda order, line: order.menu.set_price("M010", 9500),  # 가게에서 값을 바꿈
    ],
)
def test_any_change_after_confirming_undoes_it(order, change):
    line = order.add_item("M010", qty=2)
    order.confirm(TOUCH)
    change(order, line)
    assert not order.confirmed
    assert refused(order.start_pay) == "need_confirm"


def test_cannot_confirm_when_an_item_went_sold_out(order):
    order.add_item("M012")
    order.menu.set_sold_out("M012")
    assert refused(order.confirm, TOUCH) == "sold_out"


def test_sold_out_after_confirming_undoes_it(order):
    order.add_item("M012")
    order.confirm(TOUCH)
    order.menu.set_sold_out("M012")
    assert refused(order.start_pay) == "need_confirm"
    assert refused(order.confirm, TOUCH) == "sold_out"


def test_a_line_cannot_be_changed_from_outside(order):
    line = order.add_item("M010")
    with pytest.raises(TypeError):
        line.options["G01"] = "hot"
    with pytest.raises(AttributeError):
        line.qty = 9
    with pytest.raises(AttributeError):
        order.shares = (1,)
