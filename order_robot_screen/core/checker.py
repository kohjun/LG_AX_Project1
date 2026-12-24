"""검사기. 화면을 손님에게 보이기 전에 기준표(criteria.json)의 여덟 가지를 잰다.

    result = check(screen, menu, order)       # 화면 한 쪽
    result = check_spec(spec, menu, order)    # 설계서 하나. 모든 쪽을 그려서 검사한다

    {"pass": False,
     "fails": [{"id": "C7", "where": "건네는 말", "got": "4줄이 되는데 2줄까지만 됨", "need": "..."}],
     "table": [{"id": "C1", "name": "글자 높이", "pass": True, "got": "가장 작은 글자 12.0mm", "need": "..."}, ...]}

fails는 AI에게 그대로 돌려줘 다시 쓰게 하는 까닭이고, table은 사람이 보는 검사표다.

틀이 스스로 적어 둔 말(글의 폭, 바탕색, 잠긴 것의 이름표)에 기대지 않는다. 화면에 놓인 것의 자리와 글,
누르면 일어나는 일을 다시 재고 메뉴판과 주문에 견준다. 틀이 틀려도 여기서 걸리게 하려는 것이다.
그래서 잠긴 것의 규칙도 틀(frame.needed_locks)과 따로 한 번 더 적었다. 둘이 어긋나면 시험이 알려 준다.

기준마다 보는 것이 겹치지 않게 했다. 있어야 할 것이 놓였는가는 C4, C5, C6, C8이 보고,
놓인 것이 화면 밖으로 나가거나 가려지지 않았는가는 C7이 혼자 본다. 그래서 넘친 화면은 C7에 걸린다.
크게 넘쳐서 금액이 옆 메뉴의 칸까지 밀려나면 어느 메뉴의 값인지 알 수 없으므로 C5에도 함께 걸린다.

BUILD 01에서는 틀이 계산한 자리를 읽는다. BUILD 02부터는 브라우저에서 잰 값으로 같은 모양의 결과를 낸다.
"""

from __future__ import annotations

import math
import re

from core.draw import COLORS, paint, stage_bg
from core.frame import WORDS, Screen, fill
from core.menu import Menu, MenuError
from core.money import won
from core.order import ORDERING, PAID, PAYING, Order, OrderError
from core.pay import APPROVED
from core.spec import _MONEY, problems
from core.textsize import criteria, glyph_mm, px_per_mm, text_width

IDS = ("C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8")
MAX_FAILS = 6  # 한 기준에서 알려 주는 곳은 여섯까지. 그보다 많으면 나머지는 개수만 알린다
SLACK = 0.5  # 자리를 견줄 때 봐주는 픽셀. 글의 폭을 올림해서 생기는 차이다

# 누르면 일어나는 일의 모양. 이름: 뒤에 붙는 값의 개수
ACTS = {
    "open": 1, "add": 1, "edit": 1, "qty": 2, "remove": 1, "option": 3, "answer": 1, "pay": 1, "split": 1, "page": 1,
    "confirm": 0, "home": 0, "cancel": 0, "staff": 0, "cart": 0,
}
MENU_PARTS = ("menu_card", "menu_detail", "compare")  # 메뉴가 나오는 부품
FREE = ("건네는 말", "notice", "ask의 물음", "ask의 답")  # AI가 쓴 글이 놓이는 자리
LOCKED = ("직원 호출", "처음으로", "취소", "합계", "가격", "알레르기 재료", "주문 내역", "결제 전 확인", "낼 돈")

_SHOWN = re.compile(r"[₩￦]\s*[\d,]*\d|\d[\d,]*\s*원")  # 틀이 금액을 적는 모양


def contrast(a: str, b: str) -> float:
    """두 색(COLORS의 이름)의 대비. WCAG의 식."""
    high, low = sorted((_luminance(COLORS[a]), _luminance(COLORS[b])), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _luminance(color: str) -> float:
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _down(value: float, digits: int = 1) -> str:
    """내림해서 적는다. 11.96mm를 12.0mm로 적으면 통과한 것처럼 보이기 때문이다."""
    unit = 10 ** digits
    return f"{math.floor(value * unit + 1e-9) / unit:.{digits}f}"


def _rect(item) -> tuple[float, float, float, float]:
    return item.x, item.y, item.x + item.w, item.y + item.h


def _apart(a: tuple, b: tuple) -> bool:
    return a[2] <= b[0] + SLACK or b[2] <= a[0] + SLACK or a[3] <= b[1] + SLACK or b[3] <= a[1] + SLACK


def _inside(a: tuple, b: tuple) -> bool:
    return a[0] >= b[0] - SLACK and a[1] >= b[1] - SLACK and a[2] <= b[2] + SLACK and a[3] <= b[3] + SLACK


def _holds(box: tuple, thing: tuple) -> bool:
    """그것의 한가운데가 상자 안에 있는가. 넘쳐서 조금 삐져나온 것도 제 상자의 것으로 친다."""
    cx, cy = (thing[0] + thing[2]) / 2, (thing[1] + thing[3]) / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def _gap(a: tuple, b: tuple) -> float:
    """두 네모 사이의 거리. 닿거나 겹치면 0."""
    return math.hypot(max(a[0] - b[2], b[0] - a[2], 0), max(a[1] - b[3], b[1] - a[3], 0))


def _area(rect: tuple) -> float:
    return max(rect[2] - rect[0], 0) * max(rect[3] - rect[1], 0)


class _Run:
    """화면 한 쪽을 한 번 잰다."""

    def __init__(self, screen: Screen, menu: Menu, order: Order | None, rules: dict):
        self.s, self.menu, self.order, self.rules = screen, menu, order, rules
        self.items = screen.items
        self.lang = screen.lang
        self.stage = (0, 0, screen.width, screen.height)
        self.kinds = {part["part"] for part in screen.spec["parts"]}
        self.fails: dict[str, list[dict]] = {cid: [] for cid in IDS}
        self.seen: dict[str, object] = {}  # 잰 값. 검사표에 적는다
        self.rects = [self._ink(item) if item.kind == "text" else _rect(item) for item in self.items]
        self.paints = [paint(item.cls, item.pointed) if item.kind in ("box", "button") else ("", "") for item in self.items]
        every = list(enumerate(self.items))
        self.texts = [(i, item) for i, item in every if item.kind == "text"]
        self.icons = [(i, item) for i, item in every if item.kind == "icon"]
        self.buttons = [(i, item) for i, item in every if item.kind == "button"]
        self.boxes = [(i, item) for i, item in every if item.kind in ("box", "button")]
        self.painted = [i for i, _ in self.boxes if any(self.paints[i])]  # 눈에 보이는 상자
        self.bar = next((i for i, item in self.boxes if "bar" in item.cls.split()), None)

    def all(self) -> "_Run":
        for step in (self.c1, self.c2, self.c3, self.c4, self.c5, self.c6, self.c7, self.c8):
            step()
        return self

    # 도구

    def fail(self, cid: str, where: str, got: str, need: str | None = None) -> None:
        self.fails[cid].append({"id": cid, "where": where, "got": got, "need": need or self.rules["criteria"][cid]["need"]})

    def word(self, key: str) -> str:
        return WORDS[key][self.lang == "en"]

    def name(self, index: int) -> str:
        """사람과 AI에게 알려 줄 그 자리의 이름."""
        item = self.items[index]
        if item.where:
            return item.where
        if item.owner >= 0:
            owner = self.items[item.owner]
            return owner.where or owner.label or owner.act
        return item.label or item.text[:20] or item.icon or item.cls or "이름 없는 것"

    @staticmethod
    def _ink(item) -> tuple[float, float, float, float]:
        """글이 실제로 차지하는 네모. 폭은 틀이 적어 둔 값을 쓰지 않고 다시 잰다."""
        width = text_width(item.text, item.size, item.bold)
        left = item.x
        if item.align == "center":
            left += (item.w - width) / 2
        elif item.align == "right":
            left += item.w - width
        return left, item.y, left + width, item.y + item.h

    def back(self, index: int) -> str:
        """그것 밑에 실제로 칠해지는 바탕색. 먼저 놓인 상자 가운데 가장 안쪽의 것을 찾는다."""
        x0, y0, x1, y1 = self.rects[index]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        found = stage_bg(self.s.kind)
        for j in range(index):
            if self.paints[j][0]:
                bx0, by0, bx1, by1 = self.rects[j]
                if bx0 <= cx <= bx1 and by0 <= cy <= by1:
                    found = self.paints[j][0]
        return found

    def covered(self, index: int) -> bool:
        """나중에 놓인, 바탕이 칠해진 상자에 가려지는가. 제 안에 든 것은 가리는 것이 아니다."""
        rect, is_box = self.rects[index], self.items[index].kind in ("box", "button")
        for j in range(index + 1, len(self.items)):
            if self.paints[j][0] and not _apart(rect, self.rects[j]) and not (is_box and _inside(self.rects[j], rect)):
                return True
        return False

    def within(self, index: int) -> list[int]:
        """그 상자 안에 놓인 것."""
        rect = self.rects[index]
        return [j for j in range(index + 1, len(self.items)) if _holds(rect, self.rects[j])]

    def nearest(self, index: int, among: list[int]) -> list[int]:
        """그것에 가장 가까운 상자. 안에 들어 있으면 거리가 0이다. 거리가 같으면 모두 돌려준다."""
        if not among:
            return []
        gaps = {i: _gap(self.rects[index], self.rects[i]) for i in among}
        low = min(gaps.values())
        return [i for i, gap in gaps.items() if gap <= low + SLACK]

    def owned(self, kind: str, boxes: dict[int, object]) -> set[int]:
        """제 금액을 곁에 둔 상자. 금액마다 가장 가까운 상자를 찾아, 그 상자가 금액의 임자와 같은지 본다.

        금액이 엉뚱한 메뉴 곁에 놓이면 여기서 걸린다. 넘쳐서 상자 밖으로 밀려난 금액은 제 상자가 가장 가까우므로
        있는 것으로 치고, 밀려난 것 자체는 C7이 알린다.
        """
        found: set[int] = set()
        for j, text in self.texts:
            amount = text.amount
            if isinstance(amount, tuple) and len(amount) == 3 and amount[0] == kind:
                found |= {i for i in self.nearest(j, list(boxes)) if boxes[i] == amount[1]}
        return found

    def pressable(self, act: str) -> int | None:
        """그 일을 하는 버튼."""
        return next((i for i, item in self.buttons if item.act == act), None)

    def amounts(self, kind: str, what: object, among: list[int] | None = None) -> list[int]:
        """화면에 놓인 그 금액."""
        indices = [i for i, _ in self.texts] if among is None else among
        found = []
        for i in indices:
            amount = self.items[i].amount
            if isinstance(amount, tuple) and amount[:2] == (kind, what):
                found.append(i)
        return found

    def allergen(self, name: str) -> str:
        return self.menu.allergens[name] if self.lang == "en" else name

    def allergens_in(self, indices: list[int]) -> tuple[set[str], set[str]] | None:
        """그 글들에 적힌 알레르기 재료. (들어 있는 것, 고르면 더해지는 것). 적혀 있지 않으면 None.

        좁은 칸에서는 줄이 낱말 가운데에서도 나뉜다. 어디서 나뉘었든 읽을 수 있게 빈칸을 모두 빼고 읽는다.
        """
        def squeeze(text: str) -> str:
            return "".join(text.split())

        head, picked, none = squeeze(self.word("allergens")), squeeze(self.word("if_picked")), squeeze(self.word("none"))
        joined: dict[str, str] = {}
        for i in indices:  # 줄이 나뉜 글은 자리의 이름이 같다. 이어 붙여서 읽는다
            item = self.items[i]
            if item.kind == "text":
                joined[item.where] = joined.get(item.where, "") + squeeze(item.text)
        found = [text for text in joined.values() if text.startswith(head)]
        if not found:
            return None
        known = {squeeze(shown): shown for shown in map(self.allergen, self.menu.allergens)}
        pattern = re.compile(re.escape(head) + r"(?:\([^)]*\))?:([^()]*)(?:\(" + re.escape(picked) + r":([^()]*)\))?$")
        base: set[str] = set()
        extra: set[str] = set()
        for text in found:
            for chunk in re.split("(?=" + re.escape(head) + ")", text):  # 길면 여러 토막으로 나뉘어 적힌다
                if not chunk:
                    continue
                matched = pattern.match(chunk)
                if not matched:
                    return None
                for names, into in ((matched.group(1), base), (matched.group(2), extra)):
                    into.update(known.get(name, name) for name in (names or "").split(",") if name and name != none)
        return base, extra

    # C1 글자 높이

    def c1(self) -> None:
        need = self.rules["criteria"]["C1"]["min_mm"]
        smallest = None
        for i, item in self.texts:
            mm = glyph_mm(item.size, self.rules)
            smallest = mm if smallest is None else min(smallest, mm)
            if mm < need:
                self.fail("C1", self.name(i), f"글자 높이 {_down(mm)}mm", f"{need}mm 이상")
        self.seen["C1"] = smallest

    # C2 글자와 바탕의 대비

    def c2(self) -> None:
        rule = self.rules["criteria"]["C2"]
        need_text, need_graphic = rule["min_ratio"], rule["min_ratio_graphic"]
        low: dict[str, float | None] = {"text": None, "graphic": None}

        def note(kind: str, ratio: float) -> None:
            low[kind] = ratio if low[kind] is None else min(low[kind], ratio)

        for i, item in enumerate(self.items):
            if item.kind in ("text", "icon"):
                if item.fg not in COLORS:
                    self.fail("C2", self.name(i), f"색 표에 없는 색 {item.fg!r}")
                    continue
                bg = self.back(i)
                ratio = contrast(item.fg, bg)
                kind, need = ("text", need_text) if item.kind == "text" else ("graphic", need_graphic)
                note(kind, ratio)
                if ratio < need:
                    what = "글" if kind == "text" else "그림"
                    self.fail("C2", self.name(i), f"대비 {_down(ratio, 2)}:1 ({what} {COLORS[item.fg]}, 바탕 {COLORS[bg]})",
                              f"{need}:1 이상")
            elif item.kind == "button":  # 누를 곳은 둘레에서 눈에 띄어야 한다
                around = self.back(i)
                edge = max([contrast(color, around) for color in self.paints[i] if color], default=1.0)
                note("graphic", edge)
                if edge < need_graphic:
                    self.fail("C2", self.name(i), f"누를 곳과 둘레의 대비 {_down(edge, 2)}:1", f"{need_graphic}:1 이상")
        self.seen["C2"] = (low["text"], low["graphic"])

    # C3 누를 곳의 크기

    def c3(self) -> None:
        rule = self.rules["criteria"]["C3"]
        need = rule["min_css_px"] * 25.4 / rule["css_px_per_inch"]
        per_mm = px_per_mm(self.rules)
        smallest = None
        for i, item in self.buttons:
            w, h = item.w / per_mm, item.h / per_mm
            if smallest is None or min(w, h) < min(smallest):
                smallest = (w, h)
            if min(w, h) < need:
                self.fail("C3", self.name(i), f"{_down(w)}×{_down(h)}mm", f"가로와 세로 {_down(need, 2)}mm 이상")
        self.seen["C3"] = smallest

    # C4 색만으로 구분하지 않음

    def c4(self) -> None:
        counts = {"on": 0, "sold": 0, "point": 0}
        for i, item in self.boxes:
            names = item.cls.split()
            if "on" in names:
                counts["on"] += 1
                if not any(self.items[j].icon == "check" for j in self.within(i)):
                    self.fail("C4", self.name(i), "고른 것인데 색 말고는 표시가 없음", "고른 것에는 표시 그림도 둠")
            if "sold" in names:
                counts["sold"] += 1
                word = self.word("sold_out")
                if not any(self.items[j].text == word for j in self.within(i)):
                    self.fail("C4", self.name(i), "품절인데 모양 말고는 표시가 없음", f"품절에는 {word!r}이라는 글도 둠")
            if item.pointed:
                counts["point"] += 1
                x0, y0, _, y1 = self.rects[i]
                marked = any(
                    icon.icon == "point" and abs(self.rects[j][2] - x0) <= 20
                    and y0 <= (self.rects[j][1] + self.rects[j][3]) / 2 <= y1
                    for j, icon in self.icons
                )
                if not marked:
                    self.fail("C4", self.name(i), "가리킨 곳인데 색 말고는 표시가 없음", "가리킨 곳에는 화살표도 둠")
        self.seen["C4"] = counts

    # C5 잠긴 것이 있음

    def c5(self) -> None:
        order = self.order
        status = order.status if order is not None else None
        found: list[str] = []

        def button(act: str, name: str, when: str) -> None:
            if self.pressable(act) is None:
                self.fail("C5", name, "누를 수 있는 버튼이 화면에 없음", f"{when} 있어야 함")
            else:
                found.append(name)

        button("staff", "직원 호출", "언제나")
        if status == ORDERING:
            button("home", "처음으로", "주문 중에는")
            button("cancel", "취소", "주문 중에는")
        elif status == PAYING:
            button("cancel", "취소", "결제 중에는")
        if status in (ORDERING, PAYING, PAID):
            if self.amounts("total", ""):
                found.append("합계")
            else:
                self.fail("C5", "합계", "합계가 화면에 보이지 않음", "주문이 있으면 언제나 있어야 함")

        # 메뉴가 나오는 상자마다 가격. 크게 보거나 견줄 때는 알레르기 재료도
        menus: set[str] = set()
        shown_menus = {i: box.key for i, box in self.boxes if box.where.split(" ")[0] in MENU_PARTS
                       and isinstance(box.key, str) and box.key in self.menu}
        priced = self.owned("price", shown_menus)
        for i, box in self.boxes:
            if i not in shown_menus:
                continue
            part = box.where.split(" ")[0]
            item, inside = self.menu.get(box.key), self.within(i)
            if i in priced:
                menus.add(item.id)
            else:
                self.fail("C5", f"{box.where}의 가격", "가격이 보이지 않음", "메뉴가 나오면 가격도 나옴")
            if part == "menu_card":
                continue
            added = {name for group_id in item.options for choice in self.menu.group(group_id).choices
                     for name in choice.allergens}
            want = ({self.allergen(name) for name in item.allergens},
                    {self.allergen(name) for name in added - set(item.allergens)})
            shown = self.allergens_in(inside)
            if shown is None:
                self.fail("C5", f"{box.where}의 알레르기", "알레르기 재료가 보이지 않음", "메뉴를 크게 보거나 견줄 때는 있어야 함")
            elif shown != want:
                self.fail("C5", f"{box.where}의 알레르기", f"적힌 것: {self._names(shown)}", f"메뉴판과 같음: {self._names(want)}")
            elif "알레르기 재료" not in found:
                found.append("알레르기 재료")
        if menus:
            found.append("가격")
        self.seen["menus"] = menus

        # 주문 내역의 줄마다 그 값
        lines: list[int] = []
        payments: list[int] = []
        line_boxes = {i: int(box.key[5:]) if box.key[5:].isdigit() else None for i, box in self.boxes
                      if isinstance(box.key, str) and box.key.startswith("line:")}
        valued = self.owned("line", line_boxes)
        for i, line_id in line_boxes.items():
            if i in valued:
                lines.append(line_id)
            else:
                box = self.items[i]
                self.fail("C5", box.where or box.key, "그 줄의 값이 보이지 않음", "주문 내역에는 줄마다 값이 있음")
        for i, _ in self.texts:
            amount = self.items[i].amount
            if isinstance(amount, tuple) and len(amount) == 3 and amount[0] == "payment":
                payments.append(amount[1])
        if lines:
            found.append("주문 내역")
        self.seen["lines"], self.seen["payments"] = lines, payments

        # 결제 전 확인. 주문 내역, 알레르기 재료, 확인 버튼의 차례이고 버튼은 마지막 쪽에만 있다
        confirm = self.pressable("confirm")
        checking = "cart" in self.kinds and order is not None and bool(order.lines)
        last = self.s.page == self.s.pages - 1
        if checking and last and confirm is None:
            self.fail("C5", "결제 전 확인", "마지막 쪽인데 확인 버튼이 없음", "주문 내역의 마지막 쪽에 있어야 함")
        if confirm is not None and not (checking and last):
            self.fail("C5", "결제 전 확인", "주문 내역을 끝까지 보기 전에 확인 버튼이 나옴", "주문 내역의 마지막 쪽에만 있어야 함")
        if confirm is not None and checking and last:
            found.append("결제 전 확인")
        self.seen["cart_allergens"] = None
        if checking:
            outside = [i for i, _ in self.texts if not any(_holds(self.rects[b], self.rects[i]) for b, box in self.boxes
                                                           if box.where.split(" ")[0] in MENU_PARTS)]
            shown = self.allergens_in(outside)
            want = {self.allergen(name) for line in order.lines for name in order.line_allergens(line)}
            if shown is not None:
                if shown[0] - want or shown[1]:
                    self.fail("C5", "cart의 알레르기", f"주문에 없는 것이 적힘: {', '.join(sorted(shown[0] - want | shown[1]))}",
                              "담은 것의 알레르기 재료와 같음")
                elif "알레르기 재료" not in found:
                    found.append("알레르기 재료")
                self.seen["cart_allergens"] = shown[0]

        # 지금 낼 돈
        if self.kinds & {"pay_methods", "pay_wait"} and order is not None:
            if status == PAYING and order.unpaid_shares():
                due = self.amounts("share", order.unpaid_shares()[0])
            else:  # 혼자 내면 낼 돈은 합계다. 잠긴 줄의 합계 말고 따로 적혀 있어야 한다
                due = [i for i in self.amounts("total", "")
                       if self.bar is None or not _inside(self.rects[i], self.rects[self.bar])]
            if due:
                found.append("낼 돈")
            else:
                self.fail("C5", "낼 돈", "지금 낼 돈이 보이지 않음", "결제 방법과 결제 대기에는 있어야 함")
        self.seen["C5"] = found

    @staticmethod
    def _names(sets: tuple[set[str], set[str]]) -> str:
        base, extra = sets
        text = ", ".join(sorted(base)) or "없음"
        return f"{text} (고르면 더해짐: {', '.join(sorted(extra))})" if extra else text

    # C6 가격 일치

    def true_amount(self, amount: object) -> int | None:
        """그 금액을 메뉴판과 주문에서 다시 읽는다. 어디서 온 것인지 알 수 없으면 None."""
        try:
            kind, what, _ = amount
            if kind == "price":
                return self.menu.get(what).price
            if kind == "extra":
                group, choice = what.split(":")
                return self.menu.group(group).choice(choice).extra
            order = self.order
            if order is None:
                return None
            if kind == "total":
                return order.total()
            if kind == "line":
                return order.line_total(order.line(what))
            if kind == "share":
                return order.shares[what]
            if kind == "payment":
                payment = order.payments[what]
                return payment.amount if payment.status == APPROVED else None
            if kind == "paid":
                return order.paid()
            if kind == "remaining":
                return order.remaining()
        except (MenuError, OrderError, LookupError, TypeError, ValueError, AttributeError):
            pass
        return None

    def c6(self) -> None:
        count = 0
        said = set()
        for amount in self.s.said:
            count += 1
            want = self.true_amount(amount)
            if want is None or want != amount[2]:
                self.fail("C6", "글의 빈칸", f"빈칸에 채운 값 {amount!r}", "주문에서 읽은 값과 같음")
            else:
                said.add(won(want, self.lang))
        for i, item in self.texts:
            if item.amount is not None:
                count += 1
                want = self.true_amount(item.amount)
                if want is None:
                    self.fail("C6", self.name(i), f"메뉴판에도 주문에도 없는 금액 {item.text!r}")
                    continue
                shown = ("+" if item.amount[0] == "extra" else "") + won(want, self.lang)
                if item.amount[2] != want or item.text != shown:
                    self.fail("C6", self.name(i), f"화면의 금액 {item.text!r}", f"메뉴판과 주문에서 읽은 {shown!r}")
            elif item.where.startswith(FREE):
                self._loose_money(item.text, self.name(i), said)
        mine: dict[int, set[str]] = {i: set() for i, _ in self.buttons}  # 버튼마다 그 곁에 보이는 금액
        for j, item in self.texts:
            if item.amount is not None:
                for i in self.nearest(j, list(mine)):
                    mine[i].add(item.text)
        for i, button in self.buttons:  # 읽어 주는 이름에 든 금액도 그 버튼에 보이는 금액이어야 한다
            for shown in _SHOWN.findall(button.label):
                if shown not in mine[i] and shown not in said:
                    self.fail("C6", self.name(i), f"읽어 주는 이름의 금액 {shown!r}", "그 버튼에 보이는 금액과 같음")
        self.seen["C6"] = count

    def _loose_money(self, text: str, where: str, said: set[str]) -> None:
        """AI가 쓴 글에는 빈칸으로 채운 금액 말고는 금액이 없어야 한다."""
        for shown in _SHOWN.findall(text):
            if shown not in said:
                self.fail("C6", where, f"글에 적힌 금액 {shown!r}", "글의 금액은 빈칸으로만 넣음")
        loose = _MONEY.search(_SHOWN.sub(" ", text))
        if loose:
            self.fail("C6", where, f"글에 적힌 금액 {loose.group().strip()!r}", "글의 금액은 빈칸으로만 넣음")

    # C7 넘침과 겹침

    def c7(self) -> None:
        out = overlap = 0
        for note in self.s.short:  # 틀이 자리를 잡다가 적어 둔 것. 얼마나 모자란지는 여기에 가장 잘 나온다
            where, _, got = note.partition(": ")
            self.fail("C7", where, got)
            out += 1
        drawn = [i for i, item in enumerate(self.items) if item.kind != "box" or any(self.paints[i])]
        for i in drawn:
            if not _inside(self.rects[i], self.stage):
                self.fail("C7", self.name(i), "화면 밖으로 나감")
                out += 1
        for i, item in self.texts:
            width = self.rects[i][2] - self.rects[i][0]
            if width > item.w + SLACK:
                self.fail("C7", self.name(i), f"글이 제 칸보다 {math.ceil(width - item.w)}픽셀 김")
                out += 1
            if item.h < item.size:
                self.fail("C7", self.name(i), "글이 제 줄보다 큼")
                out += 1
        # 상자끼리는 떨어져 있거나, 나중에 놓인 것이 먼저 놓인 것 안에 온전히 들어 있어야 한다(품은 것).
        # 거꾸로면 먼저 놓인 것이 가려진 것이다. 누를 곳 안에 다른 누를 곳이 들어 있어도 안 된다
        for n, a in enumerate(self.painted):
            for b in self.painted[n + 1:]:
                ra, rb = self.rects[a], self.rects[b]
                both_buttons = self.items[a].kind == self.items[b].kind == "button"
                if _apart(ra, rb):
                    continue
                if _inside(rb, ra) and not both_buttons:
                    # 누를 곳 안의 작은 딱지는 괜찮다. 절반 넘게 덮으면 누를 곳이 가려진 것이다
                    if self.items[a].kind == "button" and _area(rb) * 2 > _area(ra):
                        self.fail("C7", self.name(a), "다른 것에 가려짐")
                        overlap += 1
                    continue
                self.fail("C7", f"{self.name(a)}, {self.name(b)}", "서로 겹침")
                overlap += 1
        for i, item in self.texts + self.icons:
            if item.icon != "point":  # 가리키는 화살표는 일부러 테두리에 걸쳐 둔다
                crossed = next((j for j in self.painted if not _apart(self.rects[i], self.rects[j])
                                and not _inside(self.rects[i], self.rects[j])), None)
                if crossed is not None:
                    self.fail("C7", self.name(i), f"{self.name(crossed)}의 테두리에 걸침")
                    overlap += 1
                    continue
            if self.covered(i):
                self.fail("C7", self.name(i), "다른 것에 가려짐")
                overlap += 1
        for n, (a, _) in enumerate(self.texts):
            for b, _ in self.texts[n + 1:]:
                if not _apart(self.rects[a], self.rects[b]):
                    self.fail("C7", f"{self.name(a)}, {self.name(b)}", "글이 서로 겹침")
                    overlap += 1
        self.seen["C7"] = (out, overlap)

    # C8 누를 곳 표시

    def c8(self) -> None:
        point = self.s.spec.get("point_at")
        pointed = [i for i, item in enumerate(self.items) if item.pointed]
        self.seen["C8"] = None
        self.seen["pointed"] = bool(pointed)
        if point is None:
            for i in pointed:
                self.fail("C8", self.name(i), "설계서가 가리키지 않은 곳이 가리켜짐")
        elif self.s.page == 0:  # 가리킨 곳은 손님이 처음 보는 쪽에 있어야 한다
            hits = [i for i in pointed if self.items[i].kind == "button" and point in (self.items[i].key, self.items[i].act)
                    and self.items[i].act]
            if len(pointed) == 1 and len(hits) == 1:
                self.seen["C8"] = point
            elif pointed:
                self.fail("C8", f"point_at {point}", "가리킨 곳이 한 곳이 아니거나 눌리지 않음", "첫 쪽에 있고 눌리는 한 곳")
            else:
                there = any(box.key == point for _, box in self.boxes)
                why = "누를 수 없는 곳임(품절이거나 버튼이 아님)" if there else "첫 쪽에 없거나 지금은 없는 버튼임"
                self.fail("C8", f"point_at {point}", why, "첫 쪽에 있고 눌리는 한 곳")
        for i, button in self.buttons:
            verb, *values = button.act.split(":")
            if ACTS.get(verb) != len(values) or not all(values):
                self.fail("C8", self.name(i), f"누르면 할 일을 알 수 없음({button.act!r})", "누를 곳마다 할 일이 있음")
            if not button.label.strip():
                self.fail("C8", self.name(i), "읽어 줄 이름이 없음", "누를 곳마다 이름이 있음")


def check(screen: Screen, menu: Menu, order: Order | None = None, rules: dict | None = None) -> dict:
    """화면 한 쪽을 검사한다. 주문은 그 화면을 그릴 때 쓴 것을 그대로 준다."""
    rules = rules or criteria()
    return _result([_Run(screen, menu, order, rules).all()], rules, [])


def check_spec(spec: object, menu: Menu, order: Order | None = None, rules: dict | None = None) -> dict:
    """설계서 하나를 검사한다. 모든 쪽을 그려서 재고, 쪽을 넘기다 빠진 것이 없는지도 본다.

    손님이 쪽을 넘길 때는 AI를 부르지 않으므로, 첫 쪽만이 아니라 모든 쪽이 통과해야 화면에 올린다.
    형식에 맞지 않는 설계서는 그리지 않고 까닭만 돌려준다(id는 "S").
    """
    rules = rules or criteria()
    found = problems(spec, menu, order)
    if found:
        fails = []
        for problem in found:
            where, colon, got = problem.partition(": ")
            fails.append({"id": "S", "where": where if colon else "설계서", "got": got if colon else problem,
                          "need": "설계서의 형식에 맞음"})
        return {"pass": False, "fails": fails, "table": [], "pages": 0}
    first = fill(spec, menu, order, page=0)
    screens = [first] + [fill(spec, menu, order, page=page) for page in range(1, first.pages)]
    runs = [_Run(screen, menu, order, rules).all() for screen in screens]
    result = _result(runs, rules, _whole(runs, screens, menu, order, rules))
    result["pages"] = len(screens)
    return result


def _whole(runs: list[_Run], screens: list[Screen], menu: Menu, order: Order | None, rules: dict) -> list[dict]:
    """쪽을 모두 모아야 보이는 것. 쪽을 넘기다 빠지거나 두 번 나온 것이 없는가."""
    fails: list[dict] = []

    def fail(cid: str, where: str, got: str, need: str | None = None) -> None:
        fails.append({"id": cid, "where": where, "got": got, "need": need or rules["criteria"][cid]["need"]})

    spec = screens[0].spec
    kinds = {part["part"] for part in spec["parts"]}
    for n, screen in enumerate(screens):
        if screen.page != n or screen.pages != len(screens):
            fail("C7", f"{n + 1}쪽", f"쪽수가 맞지 않음({screen.page + 1}/{screen.pages})", f"{n + 1}/{len(screens)}")

    wanted = [part["menu_id"] for part in spec["parts"] if part["part"] in ("menu_card", "menu_detail")]
    wanted += [menu_id for part in spec["parts"] if part["part"] == "compare" for menu_id in part["menu_ids"]]
    shown = set().union(*(run.seen["menus"] for run in runs))
    for menu_id in wanted:
        if menu_id not in shown:
            fail("C5", f"{menu_id}의 가격", "어느 쪽에도 나오지 않음", "설계서의 메뉴는 모두 가격과 함께 나옴")

    if order is not None and kinds & {"cart", "receipt"}:
        lines = [line_id for run in runs for line_id in run.seen["lines"]]
        for line in order.lines:
            if lines.count(line.line_id) != 1:
                fail("C5", f"주문 내역 {line.line_id}번 줄", f"{lines.count(line.line_id)}번 나옴", "쪽을 넘기는 동안 한 번씩 나옴")
        if "receipt" in kinds:
            paid = [seq for run in runs for seq in run.seen["payments"]]
            for seq, payment in enumerate(order.payments):
                if payment.status == APPROVED and paid.count(seq) != 1:
                    fail("C5", f"결제 {seq + 1}", f"{paid.count(seq)}번 나옴", "승인된 결제는 영수증에 한 번씩 나옴")
        if "cart" in kinds and order.lines:
            want = {runs[0].allergen(name) for line in order.lines for name in order.line_allergens(line)}
            got = set().union(*(run.seen["cart_allergens"] or set() for run in runs))
            if got != want:
                missing = ", ".join(sorted(want - got)) or "없음"
                fail("C5", "cart의 알레르기", f"빠진 것: {missing}", "담은 것의 알레르기 재료가 모두 나옴")

    point = spec.get("point_at")
    if point is not None and runs[0].seen["C8"] is None:  # 다른 쪽에 있으면 어디인지 알려 준다
        later = next((n for n, run in enumerate(runs) if n and run.seen["pointed"]), None)
        if later is not None:
            for entry in runs[0].fails["C8"]:
                if entry["where"] == f"point_at {point}":
                    entry["got"] = f"{later + 1}쪽에 있어서 처음에는 보이지 않음"
    return fails


def _result(runs: list[_Run], rules: dict, whole: list[dict]) -> dict:
    """잰 것을 정해진 모양으로 묶는다."""
    by_id: dict[str, list[dict]] = {cid: [] for cid in IDS}
    seen_keys: set[tuple] = set()
    for run in runs:
        for cid in IDS:
            for entry in run.fails[cid]:
                key = (cid, entry["where"], entry["got"])
                if key in seen_keys:  # 잠긴 줄처럼 쪽마다 같은 것은 한 번만 알린다
                    continue
                seen_keys.add(key)
                where = f"{run.s.page + 1}쪽 {entry['where']}" if len(runs) > 1 else entry["where"]
                by_id[cid].append({**entry, "where": where})
    for entry in whole:
        by_id[entry["id"]].append(entry)

    fails: list[dict] = []
    for cid in IDS:
        entries = by_id[cid]
        fails += entries[:MAX_FAILS]
        if len(entries) > MAX_FAILS:
            fails.append({"id": cid, "where": "그 밖", "got": f"같은 기준에서 {len(entries) - MAX_FAILS}곳 더 있음",
                          "need": rules["criteria"][cid]["need"]})

    table = []
    for cid in IDS:
        rule, entries = rules["criteria"][cid], by_id[cid]
        if entries:
            got = f"{entries[0]['where']}: {entries[0]['got']}"
            if len(entries) > 1:
                got += f" 외 {len(entries) - 1}곳"
        else:
            got = _measured(cid, runs)
        table.append({"id": cid, "name": rule["name"], "pass": not entries, "got": got, "need": rule["need"]})
    return {"pass": not fails, "fails": fails, "table": table}


def _measured(cid: str, runs: list[_Run]) -> str:
    """통과한 기준의 잰 값을 한 줄로."""
    values = [run.seen[cid] for run in runs if run.seen.get(cid) is not None]
    if cid == "C1":
        return f"가장 작은 글자 {_down(min(values))}mm" if values else "글이 없음"
    if cid == "C2":
        texts = [text for text, _ in values if text is not None]
        graphics = [graphic for _, graphic in values if graphic is not None]
        parts = ([f"글 {_down(min(texts), 1)}:1"] if texts else []) + ([f"그림과 테두리 {_down(min(graphics), 1)}:1"] if graphics else [])
        return "가장 낮은 대비: " + ", ".join(parts) if parts else "글도 그림도 없음"
    if cid == "C3":
        if not values:
            return "누를 곳이 없음"
        w, h = min(values, key=min)
        return f"가장 작은 누를 곳 {_down(w)}×{_down(h)}mm"
    if cid == "C4":
        total = {key: sum(value[key] for value in values) for key in ("on", "sold", "point")}
        parts = [f"{name} {total[key]}곳" for key, name in (("on", "고른 것"), ("sold", "품절"), ("point", "가리킨 곳")) if total[key]]
        return ", ".join(parts) + "에 표시가 있음" if parts else "색으로 알리는 것이 없음"
    if cid == "C5":
        found = {name for value in values for name in value}
        return ", ".join(name for name in LOCKED if name in found) + " 있음"
    if cid == "C6":
        return f"금액 {sum(values)}개가 메뉴판, 주문과 같음" if sum(values) else "금액이 없음"
    if cid == "C7":
        return "넘친 곳 0, 겹친 곳 0"
    return f"{values[0]}을(를) 가리킴. 첫 쪽에 있고 눌림" if values else "가리킨 곳이 없음"


def summary(result: dict) -> str:
    """검사 결과를 한 줄로. "통과" 또는 "탈락: C7 건네는 말: 4줄이 되는데 2줄까지만 됨"."""
    if result["pass"]:
        return "통과"
    return "탈락: " + "; ".join(f"{fail['id']} {fail['where']}: {fail['got']}" for fail in result["fails"])
