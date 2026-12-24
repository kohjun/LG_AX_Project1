"""돈 시험. 가상 결제 창구, 나눠 내기, 그리고 주문이 결제를 지나가는 길."""

import pytest

from core.menu import Menu
from core.money import split_evenly, won
from core.order import CANCELLED, ORDERING, PAID, PAYING, TOUCH, Order, OrderError
from core.pay import APPROVED, DECLINED, TIMEOUT, PayError, PayResult, VirtualPay


@pytest.fixture
def menu():
    return Menu.from_file()


@pytest.fixture
def order(menu):
    """된장찌개 1, 불고기덮밥 2를 담고 화면에서 확인까지 받은 주문. 합계 31,000원."""
    order = Order(menu, table=3)
    order.add_item("M012")
    order.add_item("M007", qty=2)
    order.confirm(TOUCH)
    return order


def refused(action, *args, **kwargs):
    with pytest.raises(OrderError) as caught:
        action(*args, **kwargs)
    return caught.value.code


# 돈 계산


def test_won():
    assert won(9000) == "9,000원" and won(0) == "0원"


@pytest.mark.parametrize(
    "total, parts, shares",
    [
        (31000, 1, [31000]),
        (31000, 2, [15500, 15500]),
        (31000, 3, [10334, 10333, 10333]),
        (29000, 3, [9667, 9667, 9666]),
        (2, 3, [1, 1, 0]),
    ],
)
def test_split_evenly(total, parts, shares):
    assert split_evenly(total, parts) == shares
    assert sum(shares) == total


@pytest.mark.parametrize("total, parts", [(31000, 0), (31000, -1), (31000, 1.5), (31000.0, 2), (-1, 2), (True, 1)])
def test_split_refuses_nonsense(total, parts):
    with pytest.raises(ValueError):
        split_evenly(total, parts)


# 가상 결제 창구


def test_virtual_pay_approves_by_default():
    gateway = VirtualPay()
    first, second = gateway.request(9000, "card"), gateway.request(11000, "mobile")
    assert (first.status, first.amount, first.method, first.approval_no) == (APPROVED, 9000, "card", "V000001")
    assert second.approval_no == "V000002" and second.ok


def test_virtual_pay_follows_the_script():
    gateway = VirtualPay([DECLINED, TIMEOUT])
    results = [gateway.request(9000, "card") for _ in range(3)]
    assert [r.status for r in results] == [DECLINED, TIMEOUT, APPROVED]
    assert [r.approval_no for r in results] == [None, None, "V000001"]
    assert not results[0].ok and results[0].reason


@pytest.mark.parametrize("amount", [0, -1000, 9000.0, "9000", True, None])
def test_virtual_pay_refuses_a_bad_amount(amount):
    with pytest.raises(PayError):
        VirtualPay().request(amount, "card")


def test_virtual_pay_refuses_an_unknown_method_or_script():
    with pytest.raises(PayError):
        VirtualPay().request(9000, "cash")
    with pytest.raises(PayError):
        VirtualPay(["성공"])


# 주문이 결제를 지나가는 길


def test_pay_in_one_go(order):
    gateway = VirtualPay()
    assert order.start_pay() == [31000]
    assert order.status == PAYING
    result = order.pay(gateway, "card")
    assert result.ok and result.amount == 31000
    assert (order.status, order.paid(), order.remaining()) == (PAID, 31000, 0)
    assert order.audit() == []


def test_the_gateway_is_asked_for_exactly_the_total(order):
    gateway = VirtualPay()
    order.start_pay()
    order.pay(gateway, "mobile")
    assert [(r.amount, r.method) for r in gateway.requests] == [(order.total(), "mobile")]


def test_declined_and_timeout_keep_the_order_as_it_is(order):
    gateway = VirtualPay([DECLINED, TIMEOUT])
    before = order.to_dict()["lines"]
    order.start_pay()

    assert order.pay(gateway, "card").status == DECLINED
    assert order.pay(gateway, "card").status == TIMEOUT
    assert (order.status, order.paid(), order.remaining()) == (PAYING, 0, 31000)
    assert order.to_dict()["lines"] == before

    assert order.pay(gateway, "mobile").ok  # 다른 방법으로 다시
    assert order.status == PAID
    assert [p.status for p in order.payments] == [DECLINED, TIMEOUT, APPROVED]
    assert order.audit() == []


def test_order_cannot_change_while_paying(order):
    order.start_pay()
    line = order.lines[0]
    assert refused(order.add_item, "M021") == "locked"
    assert refused(order.remove_item, line.line_id) == "locked"
    assert refused(order.set_qty, line.line_id, 5) == "locked"
    assert refused(order.clear) == "locked"
    assert refused(order.confirm, TOUCH) == "locked"
    assert order.total() == 31000


def test_price_is_fixed_once_paying(order):
    order.start_pay(parts=2)
    order.menu.set_price("M012", 99000)  # 결제 중에 가게에서 값을 바꿔도
    assert order.total() == 31000  # 손님이 확인한 금액 그대로
    assert sum(order.shares) == 31000
    assert order.audit() == []


def test_split_between_three(order):
    gateway = VirtualPay()
    assert order.start_pay(parts=3) == [10334, 10333, 10333]

    order.pay(gateway, "card")
    order.pay(gateway, "mobile", share=2)
    assert (order.status, order.paid(), order.remaining()) == (PAYING, 20667, 10333)
    assert order.unpaid_shares() == [1]
    assert refused(order.pay, gateway, "card", share=0) == "already_paid"
    assert refused(order.pay, gateway, "card", share=3) == "bad_share"

    order.pay(gateway, "card")
    assert (order.status, order.paid(), order.remaining()) == (PAID, 31000, 0)
    assert order.audit() == []


def test_a_declined_share_can_be_tried_again(order):
    gateway = VirtualPay([APPROVED, DECLINED])
    order.start_pay(parts=2)
    order.pay(gateway, "card")
    assert order.pay(gateway, "card").status == DECLINED
    assert order.unpaid_shares() == [1] and order.status == PAYING
    assert order.pay(gateway, "mobile").ok and order.status == PAID


@pytest.mark.parametrize("parts", [0, -1, 11, 1.5, True, "2"])
def test_bad_number_of_people(order, parts):
    assert refused(order.start_pay, parts=parts) == "bad_parts"
    assert order.status == ORDERING


def test_pay_needs_the_paying_state_and_a_known_method(order):
    gateway = VirtualPay()
    assert refused(order.pay, gateway, "card") == "not_paying"
    order.start_pay()
    assert refused(order.pay, gateway, "cash") == "bad_method"
    assert gateway.requests == []


def test_going_back_needs_a_new_confirmation(order):
    order.start_pay()
    order.pay(VirtualPay([DECLINED]), "card")
    order.back_to_order()
    assert order.status == ORDERING and order.shares == ()
    order.add_item("M021")  # 계란말이를 더 담고
    assert refused(order.start_pay) == "need_confirm"
    assert order.confirm(TOUCH) == 39000
    assert order.start_pay() == [39000]


def test_cannot_go_back_or_cancel_after_someone_paid(order):
    order.start_pay(parts=2)
    order.pay(VirtualPay(), "card")
    assert refused(order.back_to_order) == "already_paid"
    assert refused(order.cancel) == "already_paid"
    assert order.status == PAYING


def test_cancel(order):
    order.cancel()
    assert order.status == CANCELLED
    assert refused(order.add_item, "M012") == "locked"
    assert refused(order.start_pay) == "locked"
    order.cancel()  # 두 번 눌러도 그대로


def test_cancel_while_paying(order):
    order.start_pay()
    order.pay(VirtualPay([TIMEOUT]), "card")
    order.cancel()
    assert order.status == CANCELLED and order.paid() == 0


class WrongAmountGateway:
    """요청과 다른 금액을 승인했다고 답하는 고장 난 창구."""

    def request(self, amount, method):
        return PayResult(APPROVED, amount - 1000, method, approval_no="X1")


def test_an_answer_that_does_not_match_the_request_is_not_a_payment(order):
    order.start_pay()
    with pytest.raises(PayError):
        order.pay(WrongAmountGateway(), "card")
    assert (order.status, order.paid(), order.payments) == (PAYING, 0, ())


def test_the_split_can_be_changed_before_anyone_pays(order):
    assert refused(order.resplit, 2) == "not_paying"  # 결제로 넘어가기 전에는 바꿀 것이 없다
    order.start_pay(parts=2)
    order.menu.set_price("M012", 99000)
    assert order.resplit(4) == [7750, 7750, 7750, 7750]  # 굳은 금액 그대로 다시 나눈다
    assert order.resplit(1) == [31000] and order.total() == 31000
    for parts in (0, -1, 11, 2.5, True, "2"):
        assert refused(order.resplit, parts) == "bad_parts"
    assert list(order.shares) == [31000] and order.audit() == []


def test_the_split_cannot_be_changed_after_someone_paid(order):
    order.start_pay(parts=3)
    order.pay(VirtualPay([DECLINED]), "card")  # 거절은 낸 것이 아니다
    assert order.resplit(2) == [15500, 15500]
    order.pay(VirtualPay(), "card")
    assert refused(order.resplit, 3) == "already_paid"
    assert list(order.shares) == [15500, 15500] and order.remaining() == 15500


def test_the_next_answers_can_be_planned_while_running():
    gateway = VirtualPay()
    gateway.plan(DECLINED, then=TIMEOUT)
    assert [gateway.request(1000, "card").status for _ in range(3)] == [DECLINED, TIMEOUT, TIMEOUT]
    gateway.plan(then=APPROVED)
    assert gateway.request(1000, "card").ok
    with pytest.raises(PayError):
        gateway.plan("maybe")
    with pytest.raises(PayError):
        gateway.plan(then="maybe")
