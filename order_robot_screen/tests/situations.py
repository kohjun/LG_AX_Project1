"""시험에서 함께 쓰는 주문 상황과 화면 점검."""

from __future__ import annotations

import random

from core.checker import check
from core.frame import Screen, fill
from core.menu import Menu
from core.money import won
from core.order import TOUCH, Order
from core.pay import VirtualPay
from core.spec import ONLY_ONCE, SCREENS
from core.textsize import font_px


def ordering(menu: Menu) -> Order:
    """세 가지를 담은 주문 중인 테이블."""
    order = Order(menu, table=3)
    order.add_item("M012", 2, {"G03": ["rice"]})
    order.add_item("M007", 1, {"G02": "large"})
    order.add_item("M004", 1, {"G01": "mild", "G04": ["cheese"]})
    return order


def confirmed(menu: Menu) -> Order:
    order = ordering(menu)
    order.confirm(TOUCH)
    return order


def paying(menu: Menu, parts: int = 2) -> Order:
    order = confirmed(menu)
    order.start_pay(parts)
    return order


def paid(menu: Menu) -> Order:
    order = paying(menu)
    gateway = VirtualPay()
    order.pay(gateway, "card")
    order.pay(gateway, "mobile")
    return order


def situation(kind: str, menu: Menu) -> tuple[Order | None, dict]:
    """그 화면을 띄울 수 있는 주문과, 기본 화면에 알려 줘야 하는 것."""
    if kind == "face":
        return None, {}
    if kind == "menu_detail":
        return ordering(menu), {"menu_id": "M004"}
    if kind == "pay_methods":
        return confirmed(menu), {}
    if kind == "pay_wait":
        return paying(menu), {"method": "card"}
    if kind == "receipt":
        return paid(menu), {}
    return ordering(menu), {}


def all_pages(spec: dict, menu: Menu, order: Order | None) -> list[Screen]:
    first = fill(spec, menu, order)
    return [first] + [fill(spec, menu, order, page=page) for page in range(1, first.pages)]


def text_box(item) -> tuple[float, float, float, float]:
    """글이 실제로 차지하는 네모."""
    left = item.x + (item.w - item.need_w) / 2 if item.align == "center" else item.x
    return left, item.y, left + item.need_w, item.y + item.h


def overlap(a: tuple, b: tuple) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def check_amounts(screen: Screen, menu: Menu, order: Order | None) -> None:
    """화면에 나온 금액이 모두 메뉴판과 주문에서 온 값인가."""
    for item in screen.items:
        if not item.amount:
            continue
        kind, what, value = item.amount
        if kind == "price":
            assert value == menu.get(what).price
        elif kind == "extra":
            group, choice = what.split(":")
            assert value == menu.group(group).choice(choice).extra
        elif kind == "total":
            assert value == order.total()
        elif kind == "line":
            assert value == order.line_total(order.line(what))
        elif kind == "share":
            assert value == order.shares[what]
        elif kind == "payment":
            assert value == order.payments[what].amount
        else:
            raise AssertionError(f"모르는 금액의 종류: {kind}")
        shown = won(value, screen.lang)
        assert item.text == ("+" + shown if kind == "extra" else shown)
    for kind, _, value in screen.said:
        assert value == {"total": order.total, "paid": order.paid, "remaining": order.remaining}[kind]()


def check_locks(screen: Screen) -> None:
    assert set(screen.need) <= set(screen.locked)


def check_sound(screen: Screen, menu: Menu, order: Order | None) -> None:
    """넘침도 겹침도 없고, 글자가 기준보다 작지 않고, 잠긴 것과 금액이 맞는가. 검사기도 같은 말을 하는가."""
    result = check(screen, menu, order)
    assert result["pass"], result["fails"]
    assert screen.short == []
    check_locks(screen)
    check_amounts(screen, menu, order)
    smallest = font_px(1.0)
    for item in screen.items:
        assert item.x >= 0 and item.y >= 0, item
        assert item.x + item.w <= screen.width and item.y + item.h <= screen.height, item
    for text in screen.texts:
        assert text.size >= smallest, text
        assert text.need_w <= text.w, text
    boxes = [text_box(text) for text in screen.texts]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert not overlap(a, b), (a, b)
    targets = screen.targets
    for i, a in enumerate(targets):
        assert a.w >= 24 and a.h >= 24 and a.label, a
        for b in targets[i + 1:]:
            assert not overlap((a.x, a.y, a.x + a.w, a.y + a.h), (b.x, b.y, b.x + b.w, b.y + b.h)), (a, b)


SAYS = [None, None, "드시고 싶은 것을 눌러 주세요.", "모두 {total}이에요.", "9,000원입니다", "가" * 60, "{count}개 담았어요."]


def random_spec(rng: random.Random, menu: Menu) -> tuple[dict, Order | None]:
    """아무렇게나 지은 설계서와 주문. 형식에 맞는 것도, 맞지 않는 것도 나온다."""
    ids = [item.id for item in menu.items()]
    fitting = {"face": [lambda: None], "pay_methods": [lambda: confirmed(menu), lambda: paying(menu, rng.randint(1, 4))],
               "pay_wait": [lambda: paying(menu, rng.randint(1, 4))], "receipt": [lambda: paid(menu)]}
    anything = [lambda: None, lambda: ordering(menu), lambda: confirmed(menu), lambda: paying(menu), lambda: paid(menu)]
    kind = rng.choice(list(SCREENS))
    makers = fitting.get(kind, [lambda: ordering(menu)]) if rng.random() < 0.8 else anything
    order = rng.choice(makers)()
    allowed, needed = SCREENS[kind]
    kinds = [rng.choice(sorted(needed))] + rng.choices(sorted(allowed), k=rng.randint(0, 3))
    if rng.random() < 0.8:  # 한 번만 쓰는 부품이 겹치지 않게
        kinds = [part for i, part in enumerate(kinds) if part not in ONLY_ONCE or part not in kinds[:i]]
    left = rng.sample(ids, len(ids))  # 같은 메뉴가 두 번 나오지 않게 하나씩 꺼내 쓴다
    parts = []
    for part in kinds:
        line = rng.choice(order.lines).line_id if order is not None and order.lines else 1
        parts.append({
            "menu_card": {"part": part, "menu_id": left.pop()},
            "menu_detail": {"part": part, "menu_id": left.pop(), "desc": rng.random() < 0.5},
            "compare": {"part": part, "menu_ids": [left.pop() for _ in range(rng.randint(2, 3))]},
            "qty": {"part": part, "line_id": line},
            "option_picker": {"part": part, "line_id": line, "group": rng.choice(["G01", "G02", "G03", "G04"])},
            "ask": {"part": part, "question": "어떻게 할까요?", "answers": ["네", "아니요", "직원 부르기"][: rng.randint(2, 3)]},
            "notice": {"part": part, "text": rng.choice(["잠시만요.", "남은 돈은 {remaining}이에요."])},
            "pay_wait": {"part": part, "method": rng.choice(["card", "mobile"])},
            "face": {"part": part, "mood": rng.choice(["idle", "moving", "happy"])},
        }.get(part, {"part": part}))
    spec = {"screen": kind, "parts": parts,
            "style": {"text_scale": rng.choice([1.0, 1.2, 1.5]), "per_page": rng.randint(1, 6),
                      "lang": rng.choice(["ko", "en"]), "pictures": rng.random() < 0.5}}
    say = rng.choice(SAYS)
    if say:
        spec["say"] = say
    return spec, order
