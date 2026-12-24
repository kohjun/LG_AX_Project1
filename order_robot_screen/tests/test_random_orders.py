"""마구잡이 시험. 손님이 아무렇게나 담고, 빼고, 고치고, 결제해도 돈이 맞아야 한다.

합계는 Order의 계산을 쓰지 않고 메뉴판 자료(data/menu.json)에서 따로 계산해 견준다.
씨앗(seed)이 같으면 언제나 같은 순서로 누르므로, 틀린 씨앗 번호만 알면 다시 볼 수 있다.
"""

import json
import random

import pytest

from core.menu import SEED, Menu
from core.order import CANCELLED, MAX_QTY, ORDERING, PAID, PAYING, TOUCH, VOICE, Order, OrderError
from core.pay import APPROVED, DECLINED, TIMEOUT, VirtualPay

DATA = json.loads(SEED.read_text(encoding="utf-8"))
PRICE = {m["id"]: m["price"] for m in DATA["items"]}
OPTIONS = {m["id"]: m.get("options", []) for m in DATA["items"]}
CHOICES = {g["id"]: [c["id"] for c in g["choices"]] for g in DATA["option_groups"]}
EXTRA = {(g["id"], c["id"]): c.get("extra", 0) for g in DATA["option_groups"] for c in g["choices"]}
SOLD_OUT = {m["id"] for m in DATA["items"] if m.get("sold_out")}


def total_from_the_menu_file(order: Order) -> int:
    total = 0
    for line in order.lines:
        unit = PRICE[line.menu_id]
        for group_id, picked in line.options.items():
            for choice_id in (picked,) if isinstance(picked, str) else picked:
                unit += EXTRA[(group_id, choice_id)]
        total += unit * line.qty
    return total


def random_options(rng: random.Random, menu_id: str) -> dict:
    options = {}
    for group_id in OPTIONS.get(menu_id, []):
        roll = rng.random()
        if roll < 0.4:
            continue
        if roll < 0.9:
            options[group_id] = rng.choice(CHOICES[group_id])
        else:
            options[group_id] = rng.sample(CHOICES[group_id], k=rng.randint(0, len(CHOICES[group_id])))
    if rng.random() < 0.05:
        options["G99"] = "x"  # 없는 선택 사항
    return options


def one_step(rng: random.Random, order: Order, gateway: VirtualPay) -> None:
    """손님이 아무거나 하나 한다."""
    line_id = rng.choice([line.line_id for line in order.lines] + [99])
    action = rng.choice(
        ["add"] * 6 + ["remove", "remove", "qty", "option", "option", "clear"]
        + ["say_pay", "touch_confirm", "touch_confirm", "start_pay", "start_pay", "pay", "pay", "pay", "back", "cancel"]
    )
    if action == "add":
        menu_id = rng.choice(list(PRICE) + ["M999"])
        order.add_item(menu_id, qty=rng.choice([1, 1, 1, 2, 3, 0, MAX_QTY + 5]), options=random_options(rng, menu_id))
    elif action == "remove":
        order.remove_item(line_id, qty=rng.choice([None, 1, 2, 0]))
    elif action == "qty":
        order.set_qty(line_id, rng.choice([1, 2, 5, 0, MAX_QTY + 1]))
    elif action == "option":
        group_id = rng.choice(list(CHOICES))
        order.set_option(line_id, group_id, rng.choice(CHOICES[group_id] + [[], "none"]))
    elif action == "clear":
        order.clear()
    elif action == "say_pay":
        order.confirm(VOICE)
    elif action == "touch_confirm":
        order.confirm(TOUCH)
    elif action == "start_pay":
        order.start_pay(parts=rng.choice([1, 1, 2, 3, 4, 0]))
    elif action == "pay":
        order.pay(gateway, rng.choice(["card", "mobile", "card", "cash"]), share=rng.choice([None, None, 0, 1, 7]))
    elif action == "back":
        order.back_to_order()
    else:
        order.cancel()


def check_money(order: Order, gateway: VirtualPay) -> None:
    state = order.to_dict()
    total = total_from_the_menu_file(order)

    # 화면에 나갈 금액은 메뉴판과 같다
    assert order.total() == state["total"] == total
    assert sum(line["line_total"] for line in state["lines"]) == total
    assert all(line["line_total"] == line["unit_price"] * line["qty"] for line in state["lines"])

    # 주문 내역은 말이 된다
    assert all(1 <= line.qty <= MAX_QTY for line in order.lines)
    assert all(line.menu_id in PRICE and line.menu_id not in SOLD_OUT for line in order.lines)
    keys = [(line.menu_id, tuple(line.options.items())) for line in order.lines]
    assert len(keys) == len(set(keys)), "같은 메뉴와 선택이 두 줄로 나뉨"

    # 결제 창구에서 승인된 돈과 주문이 아는 돈이 같다
    approved = sum(result.amount for result in gateway.requests if result.ok)
    assert order.paid() == state["paid"] == approved
    assert 0 <= order.paid() <= total
    assert state["remaining"] == total - approved

    if order.status in (PAYING, PAID):
        assert sum(order.shares) == total > 0
    else:
        assert order.shares == ()
    if order.status == PAID:
        assert approved == total
    if order.status == CANCELLED:
        assert approved == 0
    assert order.audit() == []


@pytest.mark.parametrize("seed", range(300))
def test_money_stays_right_whatever_the_customer_does(seed):
    rng = random.Random(seed)
    order = Order(Menu.from_file(), table=rng.randint(1, 6))
    gateway = VirtualPay(rng.choices([APPROVED, DECLINED, TIMEOUT], weights=[5, 2, 1], k=40))

    for _ in range(60):
        before, confirmed = order.status, order.confirmed
        try:
            one_step(rng, order, gateway)
        except OrderError:
            pass  # 거절은 정상이다. 다른 종류의 오류는 시험을 떨어뜨린다
        if before == ORDERING and order.status == PAYING:
            assert confirmed, "화면에서 확인받지 않았는데 결제로 넘어감"
        check_money(order, gateway)


def test_the_random_walk_really_reaches_every_state():
    """위 시험이 결제 끝, 취소, 나눠 내기까지 실제로 가 보는지 확인한다."""
    seen, split, declined = set(), False, False
    for seed in range(300):
        rng = random.Random(seed)
        order = Order(Menu.from_file(), table=rng.randint(1, 6))
        gateway = VirtualPay(rng.choices([APPROVED, DECLINED, TIMEOUT], weights=[5, 2, 1], k=40))
        for _ in range(60):
            try:
                one_step(rng, order, gateway)
            except OrderError:
                pass
            seen.add(order.status)
            split = split or len(order.shares) > 1
            declined = declined or any(not result.ok for result in gateway.requests)
    assert seen == {ORDERING, PAYING, PAID, CANCELLED}
    assert split and declined
