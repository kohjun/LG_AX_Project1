"""기본 화면. AI가 만든 설계서가 끝내 검사를 통과하지 못할 때, 그리고 AI 없이 터치만으로 갈 때 쓴다.

screens 폴더의 설계서 8장을 읽어 지금 상황(메뉴판, 볼 메뉴, 결제 방법, 언어)을 채워 돌려준다.
설계서 안에서 상황에 따라 달라지는 자리는 셋뿐이다.

    "$each_menu"  메뉴판의 모든 메뉴로 늘린다
    "$menu_id"    지금 볼 메뉴
    "$method"     지금 쓰는 결제 방법

글이 {"ko": ..., "en": ...}로 적혀 있으면 언어에 맞는 쪽을 고른다.

edit()는 담은 것 한 줄을 고치는 화면이다. 기본 화면 8장에는 없지만, AI 없이 터치만으로도 고칠 수 있어야 해서
코드가 만든다. 줄마다 선택 사항의 개수가 달라 파일로 두지 않았다.

samples()는 기본 화면을 검사할 때 쓰는 상황을 지금 메뉴판으로 만들어 내놓는다.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from core.menu import ONE, Menu
from core.order import TOUCH, Order
from core.pay import METHODS, VirtualPay
from core.spec import SCREENS

FOLDER = Path(__file__).resolve().parent.parent / "screens"
KINDS = tuple(SCREENS)


@lru_cache
def _read(kind: str) -> str:
    if kind not in SCREENS:
        raise ValueError(f"모르는 화면: {kind!r}. 있는 것은 {', '.join(KINDS)}")
    return (FOLDER / f"{kind}.json").read_text(encoding="utf-8")


def basic(kind: str, menu: Menu, *, lang: str = "ko", menu_id: str | None = None, method: str | None = None) -> dict:
    """그 화면의 기본 설계서."""
    spec = _pick(json.loads(_read(kind)), lang)
    given = {"$menu_id": menu_id, "$method": method}
    parts = []
    for part in spec["parts"]:
        if part.get("menu_id") == "$each_menu":
            parts += [{**part, "menu_id": item.id} for item in menu.items()]
            continue
        for key, value in part.items():
            if isinstance(value, str) and value in given:
                if given[value] is None:
                    raise ValueError(f"{kind} 화면은 {value[1:]}을(를) 알려 줘야 함")
                part = {**part, key: given[value]}
        parts.append(part)
    spec["parts"] = parts
    spec["style"] = {**spec.get("style", {}), "lang": lang}
    return spec


EDIT_SAY = {"ko": "고칠 것을 눌러 주세요.", "en": "Touch what you want to change."}


def edit(menu: Menu, order: Order, line_id: int, *, lang: str = "ko") -> dict:
    """담은 것 한 줄을 고치는 화면의 설계서. 개수와, 그 메뉴의 선택 사항을 모두 놓는다."""
    line = order.line(line_id)
    parts = [{"part": "qty", "line_id": line_id}]
    parts += [{"part": "option_picker", "line_id": line_id, "group": group_id} for group_id in menu.get(line.menu_id).options]
    return {"screen": "cart", "say": EDIT_SAY[lang], "style": {"text_scale": 1.0, "lang": lang}, "parts": parts}


def _pick(value, lang: str):
    """{"ko": ..., "en": ...}를 그 언어의 값으로 바꾼다."""
    if isinstance(value, dict):
        if set(value) == {"ko", "en"}:
            return value[lang]
        return {key: _pick(inner, lang) for key, inner in value.items()}
    if isinstance(value, list):
        return [_pick(inner, lang) for inner in value]
    return value


def sample_order(menu: Menu, full: bool = False) -> Order:
    """검사에 쓰는 주문. 지금 팔고 있는 메뉴로 만든다. full이면 팔고 있는 것을 선택 사항까지 모두 담는다."""
    order = Order(menu, table=1)
    selling = [item for item in menu.items() if not item.sold_out]
    if not full:  # 선택 사항이 있는 메뉴를 앞세워 세 가지
        selling = sorted(selling, key=lambda item: not item.options)[:3]
    for n, item in enumerate(selling):
        options = {}
        for group_id in item.options:
            group = menu.group(group_id)
            ids = [choice.id for choice in group.choices]
            options[group_id] = ids[-1] if group.kind == ONE else ids if full else ids[:1]
        order.add_item(item.id, 2 if n == 0 else 1, options)
    return order


def samples(menu: Menu, lang: str = "ko"):
    """기본 화면을 검사할 상황을 차례로 내놓는다. (이름, 설계서, 주문)

    메뉴나 품절이 바뀌면 이것으로 기본 화면 8장을 다시 그려 본다. 메뉴마다 글의 길이가 다르므로
    메뉴 하나를 크게 보는 화면은 메뉴마다 따로 본다.
    """
    yield "face", basic("face", menu, lang=lang), None
    yield "menu_list", basic("menu_list", menu, lang=lang), Order(menu, table=1)
    for item in menu.items():
        yield f"menu_detail {item.id}", basic("menu_detail", menu, lang=lang, menu_id=item.id), Order(menu, table=1)
    yield "ask", basic("ask", menu, lang=lang), Order(menu, table=1)
    yield "cart(빈 것)", basic("cart", menu, lang=lang), Order(menu, table=1)
    if all(item.sold_out for item in menu.items()):
        return
    order = sample_order(menu, full=True)
    for line in order.lines:  # 메뉴마다 선택 사항이 달라서 줄마다 본다
        yield f"cart 고치기 {line.menu_id}", edit(menu, order, line.line_id, lang=lang), order
    for name, full in (("", False), ("(모두 담음)", True)):
        yield f"cart{name}", basic("cart", menu, lang=lang), sample_order(menu, full)
        order = sample_order(menu, full)
        order.confirm(TOUCH)
        yield f"pay_methods{name}", basic("pay_methods", menu, lang=lang), order
        for method in METHODS:
            order = sample_order(menu, full)
            order.confirm(TOUCH)
            order.start_pay(2)
            yield f"pay_wait {method}{name}", basic("pay_wait", menu, lang=lang, method=method), order
        order = sample_order(menu, full)
        order.confirm(TOUCH)
        order.start_pay(2)
        gateway = VirtualPay()
        for method in METHODS:
            order.pay(gateway, method)
        yield f"receipt{name}", basic("receipt", menu, lang=lang), order
