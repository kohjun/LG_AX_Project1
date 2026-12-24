"""화면 설계서의 형식. AI는 화면 코드가 아니라 이 설계서만 쓴다.

    {
      "screen": "menu_list",
      "say":    "안 매운 메뉴 세 가지예요. 드시고 싶은 것을 눌러 주세요.",
      "style":  {"text_scale": 1.5, "per_page": 3, "lang": "ko", "pictures": true},
      "parts":  [{"part": "menu_card", "menu_id": "M012"}, {"part": "pager"}],
      "point_at": "M012"
    }

설계서에는 가격이 없다. 부품은 메뉴 번호와 주문 줄 번호만 가리키고, 이름과 가격은 틀(frame.py)이 채운다.
건네는 말에 금액이 필요하면 숫자 대신 {total} 같은 빈칸을 쓴다.
problems()는 틀린 곳을 모두 찾아 사람이 읽을 수 있는 까닭으로 돌려준다. 빈 목록이면 통과다.
"""

from __future__ import annotations

import re

from core.menu import Menu
from core.order import ORDERING, PAID, PAYING, Order
from core.pay import METHODS
from core.textsize import criteria

SCREENS = {
    # 화면: (쓸 수 있는 부품, 이 가운데 하나는 꼭 있어야 함)
    "face": ({"face", "notice"}, {"face"}),
    "menu_list": ({"menu_card", "compare", "notice", "pager"}, {"menu_card", "compare"}),
    "menu_detail": ({"menu_detail", "notice"}, {"menu_detail"}),
    "cart": ({"cart", "qty", "option_picker", "notice", "pager"}, {"cart", "qty", "option_picker"}),
    "ask": ({"ask", "notice"}, {"ask"}),
    "pay_methods": ({"pay_methods", "split", "notice"}, {"pay_methods"}),
    "pay_wait": ({"pay_wait", "notice"}, {"pay_wait"}),
    "receipt": ({"receipt", "notice", "pager"}, {"receipt"}),
}

PARTS = {
    # 부품: (쓰임, 꼭 있어야 하는 칸, 있어도 되는 칸)
    "menu_card": ("메뉴 한 개. 이름, 가격, 맵기, 품절", ("menu_id",), ()),
    "menu_detail": ("메뉴 하나를 크게. 맵기, 알레르기, 담기 버튼. desc가 참이면 설명도", ("menu_id",), ("desc",)),
    "compare": ("두세 메뉴를 나란히. menu_ids에 2~3개", ("menu_ids",), ()),
    "option_picker": ("담은 줄의 선택 사항 하나를 고르기(맵기, 곱빼기 등)", ("line_id", "group"), ()),
    "qty": ("담은 줄의 개수를 바꾸거나 빼기", ("line_id",), ()),
    "cart": ("담은 것 전체. 눌러서 확인하는 결제 전 화면에 씀", (), ()),
    "ask": ("되묻는 물음과 고를 답. answers에 2~4개", ("question", "answers"), ()),
    "notice": ("안내 한 줄", ("text",), ()),
    "pager": ("이전, 다음. 한 화면에 다 못 놓으면 틀이 알아서 넣음", (), ()),
    "pay_methods": ("결제 방법 고르기", (), ()),
    "split": ("나눠 낼 사람 수 고르기", (), ()),
    "pay_wait": ("결제를 기다리는 동안", ("method",), ()),
    "receipt": ("결제가 끝난 뒤의 내역", (), ()),
    "face": ("손님이 없을 때의 얼굴. mood는 idle, moving, happy", (), ("mood",)),
}

ONLY_ONCE = {"menu_detail", "cart", "ask", "pay_methods", "split", "pay_wait", "receipt", "face", "pager"}
MOODS = ("idle", "moving", "happy")
LANGS = ("ko", "en")
STYLE_DEFAULTS = {"text_scale": 1.0, "per_page": 6, "lang": "ko", "pictures": False}
MAX_PER_PAGE = 6
MAX_TEXT = 100  # 건네는 말, 안내, 물음의 가장 긴 길이(글자 수)
MAX_ANSWER = 20

# 건네는 말에 쓸 수 있는 빈칸. 틀이 주문에서 값을 읽어 채운다
BLANKS = ("total", "count", "remaining", "paid", "table")

_BLANK = re.compile(r"\{([^{}]*)\}")
_MONEY = re.compile(
    r"\d[\d,]*\s*(?:원|won\b|krw\b)"  # 9000원, 9,000 won
    r"|[₩￦]\s*\d"  # ₩9000
    r"|\d{1,3}(?:,\d{3})+"  # 9,000
    r"|\d{4,}"  # 네 자리가 넘는 숫자
    r"|[\d일이삼사오육칠팔구십백천만억]+\s*원",  # 구천 원, 9천원
    re.IGNORECASE,
)


class SpecError(Exception):
    """화면 설계서가 형식에 맞지 않는다. problems에 까닭이 모두 들어 있다."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def text_problems(text: object, where: str, limit: int = MAX_TEXT) -> list[str]:
    """AI가 자유롭게 쓰는 글의 검사. 금액을 직접 적지 못하게 한다."""
    if not isinstance(text, str) or not text.strip():
        return [f"{where}: 글이 비었음"]
    found = []
    if len(text) > limit:
        found.append(f"{where}: {len(text)}자는 너무 김({limit}자까지)")
    if "\n" in text or "\r" in text:
        found.append(f"{where}: 줄을 나누지 않음")
    for name in _BLANK.findall(text):
        if name not in BLANKS:
            found.append(f"{where}: 모르는 빈칸 {{{name}}}. 쓸 수 있는 것은 {', '.join('{' + b + '}' for b in BLANKS)}")
    rest = _BLANK.sub("", text)
    if "{" in rest or "}" in rest:
        found.append(f"{where}: 중괄호는 빈칸에만 씀")
    money = _MONEY.search(rest)
    if money:
        found.append(f"{where}: 금액을 직접 적지 않음({money.group().strip()!r}). 합계는 {{total}}처럼 빈칸으로 씀")
    return found


def problems(spec: object, menu: Menu, order: Order | None = None) -> list[str]:
    """설계서에서 틀린 곳을 모두 찾는다. 빈 목록이면 그릴 수 있다."""
    if not isinstance(spec, dict):
        return ["설계서는 { }로 감싼 한 덩어리여야 함"]
    found: list[str] = []
    for key in spec:
        if key not in ("screen", "say", "style", "parts", "point_at"):
            found.append(f"모르는 칸 {key!r}. 가격이나 합계는 설계서에 적지 않음")

    screen = spec.get("screen")
    if not isinstance(screen, str) or screen not in SCREENS:
        return found + [f"screen {screen!r}: 화면의 종류는 {', '.join(SCREENS)} 가운데 하나"]
    allowed, needed = SCREENS[screen]

    if spec.get("say") is not None:
        found += text_problems(spec["say"], "say")
        if order is None and isinstance(spec["say"], str) and _BLANK.search(spec["say"]):
            found.append("say: 주문이 없어서 빈칸을 채울 수 없음")
    found += style_problems(spec.get("style", {}))
    parts = spec.get("parts")
    if not isinstance(parts, list) or not parts:
        return found + ["parts: 부품이 하나도 없음"]
    kinds, seen_menus, seen_lines = [], set(), set()
    for i, part in enumerate(parts):
        where = f"parts[{i}]"
        kind = part.get("part") if isinstance(part, dict) else None
        if not isinstance(kind, str) or kind not in PARTS:
            found.append(f"{where}: 목록에 없는 부품 {kind!r}. 쓸 수 있는 것은 {', '.join(PARTS)}")
            continue
        kinds.append(kind)
        if kind not in allowed:
            found.append(f"{where}: {screen} 화면에는 {kind}을(를) 놓지 않음. 놓을 수 있는 것은 {', '.join(sorted(allowed))}")
            continue
        found += _part_problems(part, kind, where, menu, order, seen_menus, seen_lines)
    for kind in ONLY_ONCE:
        if kinds.count(kind) > 1:
            found.append(f"parts: {kind}은(는) 한 번만 씀")
    if not needed & set(kinds):
        found.append(f"parts: {screen} 화면에는 {', '.join(sorted(needed))} 가운데 하나가 있어야 함")

    found += _flow_problems(screen, order)
    point = spec.get("point_at")
    if point is not None and not found:
        names = point_names(spec)
        if not isinstance(point, str) or point not in names:
            found.append(f"point_at {point!r}: 이 화면에서 가리킬 수 있는 곳은 {', '.join(sorted(names))}")
    return found


def point_names(spec: dict) -> set[str]:
    """point_at에 적을 수 있는 이름. 메뉴 번호이거나, 틀이 놓는 버튼의 이름이다.

    가리킨 곳은 첫 쪽에 있어야 손님이 본다. 그래서 첫 쪽에는 없는 "이전"은 가리킬 수 없다.
    여기에 있는 이름이라도 지금은 누를 수 없는 것(품절, 결제 중의 "처음으로")이면 검사기의 C8이 돌려보낸다.
    """
    names = {"home", "cancel", "staff", "total", "next"}
    for part in spec["parts"]:
        kind = part["part"]
        if kind == "menu_card":
            names.add(part["menu_id"])
        elif kind == "menu_detail":
            names.add("add")
        elif kind == "compare":
            names.update(part["menu_ids"])
        elif kind == "cart":
            names.add("confirm")
        elif kind == "pay_methods":
            names.update(METHODS)
        elif kind == "ask":
            names.update(f"answer:{i}" for i in range(len(part["answers"])))
    return names


def normalize(spec: dict) -> dict:
    """빈 칸을 기본값으로 채운 설계서. problems()를 통과한 것만 넣는다."""
    return {
        "screen": spec["screen"],
        "say": spec.get("say"),
        "style": {**STYLE_DEFAULTS, **spec.get("style", {})},
        "parts": [dict(part) for part in spec["parts"]],
        "point_at": spec.get("point_at"),
    }


def style_problems(style: object) -> list[str]:
    """화면 설정에서 틀린 곳. 설계서의 style과 테이블의 화면 설정이 같은 규칙을 쓴다."""
    if not isinstance(style, dict):
        return ["style: { }로 적음"]
    found = []
    limits = criteria()["text_scale"]
    for key, value in style.items():
        if key == "text_scale":
            number = isinstance(value, (int, float)) and not isinstance(value, bool)
            if not number or not limits["min"] <= value <= limits["max"]:
                found.append(
                    f"style.text_scale {value!r}: {limits['min']}~{limits['max']}만 됨. "
                    f"{limits['min']}이 기준표의 가장 작은 글자라 그보다 줄일 수 없음"
                )
        elif key == "per_page":
            if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= MAX_PER_PAGE:
                found.append(f"style.per_page {value!r}: 1~{MAX_PER_PAGE}의 정수")
        elif key == "lang":
            if value not in LANGS:
                found.append(f"style.lang {value!r}: {', '.join(LANGS)} 가운데 하나")
        elif key == "pictures":
            if not isinstance(value, bool):
                found.append(f"style.pictures {value!r}: true 아니면 false")
        else:
            found.append(f"style: 모르는 칸 {key!r}. 쓸 수 있는 것은 {', '.join(STYLE_DEFAULTS)}")
    return found


def _part_problems(part: dict, kind: str, where: str, menu: Menu, order: Order | None, seen_menus: set, seen_lines: set):
    found = []
    _, must, may = PARTS[kind]
    for key in part:
        if key != "part" and key not in must and key not in may:
            found.append(f"{where} {kind}: 모르는 칸 {key!r}. 가격, 이름, 합계는 틀이 채우므로 적지 않음")
    missing = [key for key in must if key not in part]
    if missing:
        return found + [f"{where} {kind}: {', '.join(missing)} 칸이 없음"]

    def check_menu(menu_id: object) -> None:
        if not isinstance(menu_id, str) or menu_id not in menu:
            found.append(f"{where} {kind}: 메뉴판에 없는 번호 {menu_id!r}")
        elif menu_id in seen_menus:
            found.append(f"{where} {kind}: {menu_id}이(가) 한 화면에 두 번 나옴")
        else:
            seen_menus.add(menu_id)

    def check_line(line_id: object):
        lines = {line.line_id: line for line in order.lines} if order else {}
        if not isinstance(line_id, int) or isinstance(line_id, bool) or line_id not in lines:
            found.append(f"{where} {kind}: 주문 내역에 없는 줄 {line_id!r}")
            return None
        return lines[line_id]

    if kind in ("menu_card", "menu_detail"):
        check_menu(part["menu_id"])
        if "desc" in part and not isinstance(part["desc"], bool):
            found.append(f"{where} {kind}: desc는 true 아니면 false")
    elif kind == "compare":
        ids = part["menu_ids"]
        if not isinstance(ids, list) or not 2 <= len(ids) <= 3:
            found.append(f"{where} compare: menu_ids에는 메뉴 번호를 2~3개 적음")
        else:
            for menu_id in ids:
                check_menu(menu_id)
    elif kind == "qty":
        if check_line(part["line_id"]):
            if ("qty", part["line_id"]) in seen_lines:
                found.append(f"{where} qty: 같은 줄이 두 번 나옴")
            seen_lines.add(("qty", part["line_id"]))
    elif kind == "option_picker":
        line = check_line(part["line_id"])
        if line and (not isinstance(part["group"], str) or part["group"] not in menu.get(line.menu_id).options):
            names = ", ".join(menu.get(line.menu_id).options) or "없음"
            found.append(f"{where} option_picker: 그 줄의 메뉴에 없는 선택 사항 {part['group']!r}. 고를 수 있는 것은 {names}")
        if line:
            key = ("option", part["line_id"], str(part["group"]))
            if key in seen_lines:
                found.append(f"{where} option_picker: 같은 선택 사항이 두 번 나옴")
            seen_lines.add(key)
    elif kind == "ask":
        found += text_problems(part["question"], f"{where} ask.question")
        answers = part["answers"]
        if not isinstance(answers, list) or not 2 <= len(answers) <= 4:
            found.append(f"{where} ask: answers에는 고를 답을 2~4개 적음")
        else:
            for j, answer in enumerate(answers):
                found += text_problems(answer, f"{where} ask.answers[{j}]", MAX_ANSWER)
            if len({str(answer) for answer in answers}) != len(answers):
                found.append(f"{where} ask: 같은 답이 두 번 나옴")
    elif kind == "notice":
        found += text_problems(part["text"], f"{where} notice.text")
    elif kind == "pay_wait":
        if not isinstance(part["method"], str) or part["method"] not in METHODS:
            found.append(f"{where} pay_wait: 모르는 결제 방법 {part['method']!r}. 있는 것은 {', '.join(METHODS)}")
    elif kind == "face":
        if part.get("mood", "idle") not in MOODS:
            found.append(f"{where} face: mood는 {', '.join(MOODS)} 가운데 하나")
    return found


def _flow_problems(screen: str, order: Order | None) -> list[str]:
    """화면이 주문의 지금 상태와 맞는가. 확인을 건너뛰고 결제 화면을 띄울 수 없게 한다."""
    if screen == "face":
        return []
    if order is None:
        return [f"{screen} 화면은 주문이 있어야 그릴 수 있음"]
    if screen in ("menu_list", "menu_detail", "cart", "ask"):
        if order.status != ORDERING:
            return [f"{screen} 화면은 주문 중일 때만 띄움(지금은 {order.status})"]
    elif screen == "pay_methods":
        if order.status == ORDERING and not order.confirmed:
            return ["pay_methods 화면은 손님이 주문 내역을 눌러 확인한 뒤에만 띄움"]
        if order.status not in (ORDERING, PAYING):
            return [f"pay_methods 화면은 결제 전이나 결제 중일 때만 띄움(지금은 {order.status})"]
    elif screen == "pay_wait":
        if order.status != PAYING:
            return [f"pay_wait 화면은 결제 중일 때만 띄움(지금은 {order.status})"]
    elif screen == "receipt":
        if order.status != PAID:
            return [f"receipt 화면은 결제가 끝난 뒤에만 띄움(지금은 {order.status})"]
    return []
