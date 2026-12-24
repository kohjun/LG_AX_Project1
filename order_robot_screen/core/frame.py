"""틀. 화면 설계서를 받아 이름과 가격을 채우고, 잠긴 것을 끼워 넣고, 자리를 정한다.

    screen = fill(spec, menu, order)   # 설계서 -> 자리가 정해진 화면
    page = draw.html(screen)           # 화면 -> HTML

설계서는 메뉴 번호와 주문 줄 번호만 가리킨다. 화면에 나오는 금액은 모두 여기서 메뉴판과 주문에서 읽는다.
AI가 설계서에서 무엇을 빼든 아래의 잠긴 것은 여기서 넣는다.

    staff     직원 호출          언제나
    home      처음으로           주문 중
    cancel    취소               주문 중, 결제 중
    total     합계               주문이 있으면 언제나
    price     가격               메뉴가 나오는 곳마다
    allergens 알레르기 재료      메뉴를 크게 볼 때, 비교할 때, 결제 전 확인
    lines     주문 내역          결제 전 확인, 영수증
    confirm   결제 전 확인 버튼  담은 것이 있는 확인 화면
    amount    지금 낼 돈         결제 방법, 결제 대기

글자 크기 배율(text_scale)은 부품에만 적용한다. 틀이 놓는 건네는 말, 잠긴 줄, 쪽 넘기기는
늘 기준표의 최저 크기다. 그래서 AI가 글자를 키워도 잠긴 줄이 밀려나지 않는다.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from core.layout import Box, Canvas, Col, Cols, Icon, Item, Lead, Row, Split, Text, line_px
from core.menu import ONE, Menu, MenuItem
from core.money import won
from core.order import MAX_QTY, ORDERING, PAID, PAYING, Line, Order
from core.pay import APPROVED, METHODS
from core.spec import SpecError, normalize, problems
from core.textsize import criteria, font_px, text_width

MARGIN = 48  # 화면 양옆의 여백
EDGE = 12  # 부품과 위아래 줄 사이
GAP = 10  # 부품 사이
ROW_PAD = 10  # 메뉴 한 줄의 위아래 안쪽 여백
BAR_H = 160  # 잠긴 줄의 높이
BAR_BUTTON_H = 124
STRIP_PAD = 16  # 건네는 말의 위아래 여백
SAY_LINES = 2  # 건네는 말은 두 줄까지
PAGER_BUTTON_H = 176
ALLERGENS_PER_ROW = 6  # 결제 전 확인에서 알레르기 재료를 한 줄에 몇 개씩 적는가
PAGER_GAP = 24  # 부품과 쪽 넘기기 사이
PAGER_PAD = 24  # 쪽 넘기기의 글 양옆 여백

WORDS = {
    "home": ("처음으로", "Home"),
    "cancel": ("취소", "Cancel"),
    "staff": ("직원 호출", "Staff"),
    "staff_long": ("직원 호출", "Call staff"),
    "total": ("합계", "Total"),
    "prev": ("이전", "Prev"),
    "next": ("다음", "Next"),
    "sold_out": ("품절", "Sold out"),
    "add": ("담기", "Add"),
    "allergens": ("알레르기 재료", "Allergens"),
    "none": ("표시할 것 없음", "none listed"),
    "if_picked": ("고르면 더해짐", "with add-ons"),
    "confirm": ("이대로 결제", "Pay now"),
    "empty": ("아직 담은 것이 없어요. 메뉴를 골라 주세요.", "Nothing here yet. Please pick from the menu."),
    "remove": ("빼기", "Remove"),
    "to_pay": ("낼 돈", "To pay"),
    "share": ("{n}명 가운데 {i}번째", "Payer {i} of {n}"),
    "split": ("나눠 내기", "People paying"),
    "alone": ("혼자", "1"),
    "people": ("{n}명", "{n}"),
    "splitting": ("{n}명이 나눠 내는 중, {left}명 남음", "Split by {n}, {left} left to pay"),
    "paid_done": ("결제 끝", "Paid"),
    "more": ("이어서", "cont."),
    "approval": ("승인", "approval"),
    "qty": ("{name} {n}개", "{name} ×{n}"),
    "open": ("자세히 보기", "details"),
    "edit": ("고치기", "edit"),
    "page": ("{i}쪽으로", "page {i}"),
    "picked": ("고름", "selected"),
}

WAIT = {
    "card": ("카드를 꽂거나 대 주세요.", "Insert or tap your card."),
    "mobile": ("휴대폰을 결제기에 대 주세요.", "Hold your phone near the reader."),
}

_BLANK = re.compile(r"\{(\w+)\}")


@dataclass
class Screen:
    """자리가 정해진 화면. 검사기와 그리는 쪽이 이것을 읽는다."""

    kind: str
    lang: str
    scale: float
    width: int
    height: int
    page: int
    pages: int
    say: str | None
    spec: dict
    items: list[Item]
    short: list[str]  # 자리가 모자란 곳. 비어 있어야 넘침이 없는 것
    need: tuple[str, ...]  # 이 화면에 있어야 하는 잠긴 것
    said: list[tuple] = field(default_factory=list)  # 글의 빈칸에 채운 금액
    roots: list[tuple] = field(default_factory=list, repr=False, compare=False)  # 틀이 놓은 덩어리. Canvas.roots

    @property
    def targets(self) -> list[Item]:
        """누를 곳."""
        return [item for item in self.items if item.kind == "button"]

    @property
    def texts(self) -> list[Item]:
        return [item for item in self.items if item.kind == "text"]

    @property
    def amounts(self) -> list[tuple]:
        """화면에 나온 금액. (종류, 무엇, 값)"""
        return [item.amount for item in self.items if item.amount] + list(self.said)

    @property
    def locked(self) -> list[str]:
        """화면에 들어간 잠긴 것."""
        return sorted({item.lock for item in self.items if item.lock})

    def target(self, act: str) -> Item | None:
        return next((item for item in self.targets if item.act == act), None)


def fill(spec: dict, menu: Menu, order: Order | None = None, *, page: int = 0) -> Screen:
    """설계서를 화면으로 바꾼다. 형식에 맞지 않으면 SpecError."""
    found = problems(spec, menu, order)
    if found:
        raise SpecError(found)
    spec = normalize(spec)
    rules = criteria()
    width, height = rules["screen"]["width_px"], rules["screen"]["height_px"]
    maker = _Maker(spec, menu, order)
    blocks: list[tuple[object, bool]] = []
    part_of: dict[int, int] = {}
    for n, part in enumerate(spec["parts"]):
        made = getattr(maker, part["part"])(part)
        part_of.update((id(node), n) for node, _ in made)
        blocks += made

    cv = Canvas(point=spec["point_at"], gutter_x=MARGIN)
    if spec["screen"] == "face":
        cv.bg = "face"
    said: list[tuple] = []

    # 건네는 말
    top, say = 0, None
    if spec["say"]:
        say, said = maker.blank(spec["say"])
        strip = Box(
            Lead(Icon("eyes-idle", 110, 52, fg="onface"), Text(say, maker.F0, fg="onface", where="건네는 말"), gap=24),
            pad=(STRIP_PAD, MARGIN), cls="strip", fill="face", stretch=True, where="건네는 말",
        )
        top = strip.size(width)[1]
        cv.place(strip, 0, 0, width, top, "say")
        lines = (top - 2 * STRIP_PAD) // line_px(maker.F0)
        if lines > SAY_LINES:
            cv.short.append(f"건네는 말: {lines}줄이 되는데 {SAY_LINES}줄까지만 됨")
    said += maker.said

    # 부품. 여러 쪽이 되면 쪽 넘기기를 넣는다
    left, area_y = MARGIN, top + EDGE
    area_w, area_h = width - 2 * MARGIN, height - BAR_H - EDGE - (top + EDGE)
    full_w, pager_w = area_w, 0
    pages = _paginate(blocks, area_w, area_h, maker.per_page)
    while len(pages) > 1 and maker.pager_width(len(pages)) > pager_w:
        # 쪽 넘기기만큼 자리가 좁아져 쪽이 늘 수 있고, 쪽수가 두 자리가 되면 쪽 넘기기도 넓어진다
        pager_w = maker.pager_width(len(pages))
        area_w = full_w - pager_w - PAGER_GAP
        pages = _paginate(blocks, area_w, area_h, maker.per_page)
    page = max(0, min(page, len(pages) - 1))

    shown = _page_blocks(blocks, pages[page])
    sizes = [node.size(area_w) for node in shown]
    total_h = sum(h for _, h in sizes) + GAP * (len(sizes) - 1)
    if total_h > area_h:
        cv.short.append(f"화면: 부품의 높이가 {total_h}인데 자리는 {area_h}뿐임")
    y = area_y + ((area_h - total_h) // 2 if len(pages) == 1 and total_h < area_h else 0)
    for node, (w, h) in zip(shown, sizes):
        if w > area_w:
            cv.short.append(f"화면: 폭 {w}이 필요한데 {area_w}뿐임")
        cv.place(node, left, y, area_w, h, f"part:{part_of[id(node)]}")
        y += h + GAP
    if len(pages) > 1:
        maker.put_pager(cv, left + area_w + PAGER_GAP, area_y, pager_w, area_h, page, len(pages))

    maker.bar(cv, width, height)

    need = needed_locks(spec, order, last_page=page == len(pages) - 1)
    screen = Screen(
        kind=spec["screen"], lang=maker.lang, scale=maker.scale, width=width, height=height, page=page,
        pages=len(pages), say=say, spec=spec, items=cv.items, short=cv.short, need=tuple(sorted(need)), said=said,
        roots=cv.roots,
    )
    missing = need - set(screen.locked)
    if missing:  # 여기에 걸리면 설계서가 아니라 틀이 틀린 것이다
        raise AssertionError(f"틀이 잠긴 것을 빠뜨림: {sorted(missing)}")
    return screen


def needed_locks(spec: dict, order: Order | None, last_page: bool = True) -> set[str]:
    """이 쪽에 꼭 있어야 하는 잠긴 것.

    결제 전 확인 화면은 주문 내역, 알레르기 재료, 확인 버튼의 차례로 쪽을 넘기며 보여 준다.
    그래서 확인 버튼은 마지막 쪽에만 있고, 손님은 내역을 끝까지 넘겨야 누를 수 있다.
    """
    need = {"staff"}
    if order is not None:
        if order.status == ORDERING:
            need |= {"home", "cancel", "total"}
        elif order.status == PAYING:
            need |= {"cancel", "total"}
        elif order.status == PAID:
            need |= {"total"}
    kinds = {part["part"] for part in spec["parts"]}
    if kinds & {"menu_card", "menu_detail", "compare"}:
        need.add("price")
    if kinds & {"menu_detail", "compare"}:
        need.add("allergens")
    if "cart" in kinds and order is not None and order.lines:
        need |= {"confirm"} if last_page else set()
    if kinds & {"pay_methods", "pay_wait"}:
        need.add("amount")
    return need


def _paginate(blocks: list[tuple[object, bool]], width: int, height: int, per_page: int) -> list[list[int]]:
    """쪽마다 들어갈, 넘길 수 있는 줄의 번호. 넘길 줄이 없으면 빈 쪽 하나."""
    fixed = [node.size(width)[1] for node, paged in blocks if not paged]
    rows = [(i, node.size(width)[1]) for i, (node, paged) in enumerate(blocks) if paged]
    if not rows:
        return [[]]
    room = height - sum(fixed) - GAP * len(fixed)
    pages, current, used = [], [], 0
    for index, h in rows:
        need = h + (GAP if current else 0)
        if current and (len(current) >= per_page or used + need > room):
            pages.append(current)
            current, used, need = [], 0, h
        current.append(index)
        used += need
    pages.append(current)
    return pages


def _page_blocks(blocks: list[tuple[object, bool]], on_page: list[int]) -> list[object]:
    """이 쪽에 그릴 것. 넘길 줄은 처음 넘길 줄이 있던 자리에 모아 놓는다."""
    shown, placed = [], False
    for node, paged in blocks:
        if not paged:
            shown.append(node)
        elif not placed:
            shown += [blocks[i][0] for i in on_page]
            placed = True
    return shown


class _Maker:
    """부품 하나하나를 상자와 글로 바꾼다."""

    def __init__(self, spec: dict, menu: Menu, order: Order | None):
        self.menu, self.order = menu, order
        style = spec["style"]
        self.lang, self.scale = style["lang"], style["text_scale"]
        self.per_page, self.pictures = style["per_page"], style["pictures"]
        self.F, self.F0 = font_px(self.scale), font_px(1.0)
        self.L = line_px(self.F)
        self.fg = "onface" if spec["screen"] == "face" else "ink"
        self.said: list[tuple] = []
        # 선택 사항이 여럿이면 쪽을 넘긴다. 주문 내역과 함께 놓일 때는 내역만 넘겨서, 확인 버튼이 늘 마지막 쪽에 오게 한다
        self.page_options = all(part["part"] != "cart" for part in spec["parts"])

    # 도구

    def word(self, key: str, **values) -> str:
        return WORDS[key][self.lang == "en"].format(**values)

    def T(self, text: str, **options) -> Text:
        options.setdefault("fg", self.fg)
        return Text(text, self.F, **options)

    def money(self, value: int, kind: str, what, **options) -> Text:
        options.setdefault("fg", "price")
        return Text(won(value, self.lang), self.F, bold=True, nowrap=True, amount=(kind, what, value), **options)

    def blank(self, text: str) -> tuple[str, list[tuple]]:
        """글의 빈칸을 주문의 값으로 채운다. 금액은 여기서만 글에 들어간다."""
        order, said = self.order, []
        if order is None:
            return text, said
        values = {
            "total": ("total", order.total()), "remaining": ("remaining", order.remaining()),
            "paid": ("paid", order.paid()), "count": (None, order.count()), "table": (None, order.table),
        }

        def swap(match: re.Match) -> str:
            kind, value = values[match.group(1)]
            if kind is None:
                return str(value)
            said.append((kind, "", value))
            return won(value, self.lang)

        return _BLANK.sub(swap, text), said

    def free(self, text: str, **options) -> Text:
        """AI가 쓴 글."""
        shown, said = self.blank(text)
        self.said += said
        return self.T(shown, **options)

    def button(self, text: str, act: str, key: str = "", *, primary=False, on=False, pad=(14, 32), **options) -> Box:
        dark = primary or on
        label = Text(text, self.F, bold=True, fg="onfill" if dark else "ink", align="center", nowrap=on)
        options.setdefault("label", f"{text}, {self.word('picked')}" if on else text)
        if on:  # 고른 것은 색만이 아니라 표시로도 알린다
            label = Row(self.check(), label, gap=14)
        return Box(label, pad=pad, cls="btn primary" if primary else "btn on" if on else "btn",
                   fill="ink" if dark else "paper", act=act, key=key or act, center=True, **options)

    def check(self) -> Icon:
        return Icon("check", round(self.F * 0.6), round(self.F * 0.6), fg="onfill")

    def tag(self, key: str) -> Box:
        return Box(Text(self.word(key), self.F, bold=True, fg="onfill", nowrap=True), pad=(0, 18), cls="tag", fill="ink")

    def peppers(self, level: int) -> Row | None:
        if level <= 0:
            return None
        label = self.menu.spicy_labels[level]["en" if self.lang == "en" else "ko"]
        w, h = round(self.F * 0.42), round(self.F * 0.8)
        return Row(*[Icon("pepper", w, h, fg="price", label=label if i == 0 else "") for i in range(level)], gap=4)

    def name_row(self, item: MenuItem, where: str):
        name = Row(self.T(item.name(self.lang), bold=True, where=f"{where}의 이름"), self.peppers(item.spicy),
                   gap=20, wrap=True)
        if not self.pictures:
            return name
        side = round(self.L * 0.84)
        return Lead(Icon(f"cat-{item.category}", side, side), name, gap=20)

    def price(self, item: MenuItem, where: str):
        price = self.money(item.price, "price", item.id, where=f"{where}의 가격", lock="price")
        return Row(self.tag("sold_out"), price, gap=16) if item.sold_out else price

    def allergen_name(self, name: str) -> str:
        return self.menu.allergens[name] if self.lang == "en" else name

    def allergen_text(self, names, extra=(), more=False) -> str:
        head = f"{self.word('allergens')}({self.word('more')})" if more else self.word("allergens")
        text = f"{head}: {', '.join(map(self.allergen_name, names)) or self.word('none')}"
        if extra:
            text += f" ({self.word('if_picked')}: {', '.join(map(self.allergen_name, extra))})"
        return text

    def item_allergens(self, item: MenuItem) -> str:
        """메뉴의 알레르기 재료와, 선택 사항을 고르면 더해지는 것."""
        added = set()
        for group_id in item.options:
            for choice in self.menu.group(group_id).choices:
                added.update(choice.allergens)
        extra = [name for name in self.menu.allergens if name in added and name not in item.allergens]
        return self.allergen_text(item.allergens, extra)

    def item_label(self, item: MenuItem) -> str:
        words = [item.name(self.lang), won(item.price, self.lang)]
        if item.spicy:
            words.append(self.menu.spicy_labels[item.spicy]["en" if self.lang == "en" else "ko"])
        if item.sold_out:
            words.append(self.word("sold_out"))
        return ", ".join(words)

    def due(self) -> tuple[str, int, str, object]:
        """지금 낼 돈. (이름, 금액, 종류, 무엇)"""
        order = self.order
        if order.status == PAYING and order.unpaid_shares():
            index = order.unpaid_shares()[0]
            if len(order.shares) > 1:
                return self.word("share", n=len(order.shares), i=index + 1), order.shares[index], "share", index
            return self.word("to_pay"), order.shares[index], "share", index
        return self.word("to_pay"), order.total(), "total", ""

    # 부품. 저마다 (쌓을 것, 쪽을 넘길 수 있는가)의 목록을 돌려준다

    def menu_card(self, part: dict) -> list:
        item = self.menu.get(part["menu_id"])
        where = f"menu_card {item.id}"
        row = Box(
            Split(self.name_row(item, where), self.price(item, where)), pad=(ROW_PAD, 28), stretch=True,
            cls="row sold" if item.sold_out else "row", fill="paper", where=where, key=item.id,
            act="" if item.sold_out else f"open:{item.id}", label=f"{self.item_label(item)}, {self.word('open')}",
        )
        return [(row, True)]

    def menu_detail(self, part: dict) -> list:
        item = self.menu.get(part["menu_id"])
        where = f"menu_detail {item.id}"
        rows = [
            Split(self.name_row(item, where), self.price(item, where)),
            self.T(self.item_allergens(item), where=f"{where}의 알레르기", lock="allergens"),
        ]
        if part.get("desc") and item.desc(self.lang):
            rows.append(self.T(item.desc(self.lang), where=f"{where}의 설명"))
        if not item.sold_out:
            rows.append(self.button(self.word("add"), f"add:{item.id}", "add", primary=True, pad=(16, 32), stretch=True,
                                    label=f"{item.name(self.lang)} {self.word('add')}", where=f"{where}의 담기"))
        return [(Box(Col(*rows, gap=12), pad=(0, 28), stretch=True, where=where, key=item.id), False)]

    def compare(self, part: dict) -> list:
        columns = []
        for menu_id in part["menu_ids"]:
            item = self.menu.get(menu_id)
            where = f"compare {item.id}"
            body = Col(
                self.name_row(item, where), self.price(item, where),
                self.T(self.item_allergens(item), where=f"{where}의 알레르기", lock="allergens"), gap=8,
            )
            columns.append(Box(
                body, pad=(14, 24), stretch=True, top=True, cls="row sold" if item.sold_out else "row", fill="paper",
                where=where, key=item.id, act="" if item.sold_out else f"open:{item.id}",
                label=f"{self.item_label(item)}, {self.word('open')}",
            ))
        return [(Cols(*columns, gap=16), False)]

    def line_row(self, line: Line, where: str, *, press: bool) -> Box:
        order = self.order
        item = self.menu.get(line.menu_id)
        name = self.word("qty", name=item.name(self.lang), n=line.qty)
        options = ", ".join(order.option_text(line, self.lang))
        left = Row(self.T(name, bold=True, where=f"{where}의 이름"),
                   self.T(options, where=f"{where}의 선택") if options else None, gap=20, wrap=True)
        value = self.money(order.line_total(line), "line", line.line_id, where=f"{where}의 값")
        label = ", ".join(filter(None, [name, options, won(order.line_total(line), self.lang)]))
        return Box(
            Split(left, value), pad=(ROW_PAD, 28), stretch=True, cls="row" if press else "line", lock="lines",
            fill="paper", where=where, key=f"line:{line.line_id}",
            act=f"edit:{line.line_id}" if press else "", label=f"{label}, {self.word('edit')}" if press else label,
        )

    def cart(self, part: dict) -> list:
        """결제 전 확인. 주문 내역, 알레르기 재료, 합계와 확인 버튼을 차례로 놓고 쪽을 넘기게 한다."""
        order = self.order
        if not order.lines:
            return [(self.T(self.word("empty"), where="cart의 안내"), False)]
        blocks = [(self.line_row(line, f"cart {line.line_id}번 줄", press=True), True) for line in order.lines]
        found = {name for line in order.lines for name in order.line_allergens(line)}
        names = [name for name in self.menu.allergens if name in found]
        for start in range(0, max(len(names), 1), ALLERGENS_PER_ROW):  # 길면 여러 줄로 나눠 한 쪽에 다 들어가게 한다
            text = self.allergen_text(names[start:start + ALLERGENS_PER_ROW], more=start > 0)
            blocks.append((Box(self.T(text, where="cart의 알레르기", lock="allergens"), pad=(ROW_PAD, 28), stretch=True,
                               where="cart의 알레르기"), True))
        total = Row(
            self.T(self.word("total"), nowrap=True),
            self.money(order.total(), "total", "", where="cart의 합계", lock="total"), gap=20,
        )
        confirm = self.button(self.word("confirm"), "confirm", primary=True, lock="confirm", where="cart의 확인 버튼")
        blocks.append((Box(Split(total, confirm, middle=True, stack=True), pad=(0, 28), stretch=True,
                           where="cart의 합계 줄"), True))
        return blocks

    def qty(self, part: dict) -> list:
        line = self.order.line(part["line_id"])
        item = self.menu.get(line.menu_id)
        where = f"qty {line.line_id}번 줄"
        side = self.L + 20
        square = {"pad": (ROW_PAD, 0), "min_w": side}
        less = self.button("−", f"qty:{line.line_id}:{line.qty - 1}", where=f"{where}의 줄이기",
                           label=f"{item.name(self.lang)} −1", **square) if line.qty > 1 else None
        more = self.button("+", f"qty:{line.line_id}:{line.qty + 1}", where=f"{where}의 늘리기",
                           label=f"{item.name(self.lang)} +1", **square) if line.qty < MAX_QTY else None
        remove = self.button(self.word("remove"), f"remove:{line.line_id}", pad=(ROW_PAD, 28), where=f"{where}의 빼기",
                             label=f"{item.name(self.lang)} {self.word('remove')}")
        count = Box(self.T(str(line.qty), bold=True, nowrap=True, where=f"{where}의 개수"), pad=(0, 0), min_w=round(self.F * 1.3),
                    center=True)
        controls = Row(less, count, more, remove, gap=16)
        name = self.T(item.name(self.lang), bold=True, where=f"{where}의 이름")
        return [(Box(Split(name, controls, middle=True), pad=(ROW_PAD, 28), cls="panel", fill="bar", stretch=True,
                     where=where), False)]

    def option_picker(self, part: dict) -> list:
        line = self.order.line(part["line_id"])
        item = self.menu.get(line.menu_id)
        group = self.menu.group(part["group"])
        picked = line.options[group.id]
        chosen = {picked} if group.kind == ONE else set(picked)
        where = f"option_picker {line.line_id}번 줄 {group.id}"
        buttons = []
        for choice in group.choices:
            on = choice.id in chosen
            fg = "onfill" if on else "ink"
            extra = Text(
                "+" + won(choice.extra, self.lang), self.F, bold=True, nowrap=True, fg="onfill" if on else "price",
                amount=("extra", f"{group.id}:{choice.id}", choice.extra), where=f"{where}의 {choice.name_ko} 값",
            ) if choice.extra else None
            body = Row(
                self.check() if on else None,
                Text(choice.name(self.lang), self.F, bold=True, nowrap=True, fg=fg, where=f"{where}의 {choice.name_ko}"),
                extra, gap=14,
            )
            act = f"option:{line.line_id}:{group.id}:{choice.id}"
            buttons.append(Box(body, pad=(ROW_PAD, 26), cls="btn on" if on else "btn", fill="ink" if on else "paper",
                               act=act, key=act, where=f"{where}의 {choice.name_ko}",
                               label=choice.name(self.lang) + (f", {self.word('picked')}" if on else "")))
        head = self.T(f"{item.name(self.lang)} {group.name(self.lang)}", bold=True, where=f"{where}의 이름")
        return [(Col(head, Row(*buttons, gap=16, wrap=True, line_gap=GAP), gap=GAP), self.page_options)]

    def ask(self, part: dict) -> list:
        buttons = []
        for i, answer in enumerate(part["answers"]):
            shown, said = self.blank(answer)
            self.said += said
            buttons.append(self.button(shown, f"answer:{i}", where=f"ask의 답 {i + 1}"))
        question = self.free(part["question"], bold=True, where="ask의 물음")
        return [(Col(question, Row(*buttons, gap=16, wrap=True, line_gap=GAP), gap=16), False)]

    def notice(self, part: dict) -> list:
        text = self.free(part["text"], where="notice")
        on_face = self.fg == "onface"
        return [(Box(text, pad=(ROW_PAD, 28), cls="notice bare" if on_face else "notice", fill="" if on_face else "bar",
                     stretch=True, where="notice"), False)]

    def pager(self, part: dict) -> list:
        """설계서의 pager는 뜻만 밝힌다. 실제로 넣을지는 틀이 쪽수를 보고 정한다."""
        return []

    def pay_methods(self, part: dict) -> list:
        name, amount, kind, what = self.due()
        head = Row(self.T(name, nowrap=True),
                   self.money(amount, kind, what, where="pay_methods의 낼 돈", lock="amount"), gap=20, wrap=True)
        buttons = Cols(*[
            self.button(METHODS[method][self.lang], f"pay:{method}", method, pad=(28, 24), stretch=True,
                        where=f"pay_methods의 {METHODS[method]['ko']}")
            for method in METHODS
        ], gap=16)
        return [(Col(head, buttons, gap=14), False)]

    def split(self, part: dict) -> list:
        order = self.order
        now = len(order.shares) if order.status == PAYING else 1
        if any(payment.status == APPROVED for payment in order.payments):
            text = self.word("splitting", n=now, left=len(order.unpaid_shares()))
            return [(self.T(text, where="split의 안내"), False)]
        buttons = [
            self.button(self.word("alone") if n == 1 else self.word("people", n=n), f"split:{n}", on=n == now,
                        pad=(ROW_PAD, 30), where=f"split의 {n}명")
            for n in (1, 2, 3, 4)
        ]
        head = self.T(self.word("split"), bold=True, nowrap=True, where="split의 이름")
        return [(Row(head, *buttons, gap=16, wrap=True, line_gap=GAP), False)]

    def pay_wait(self, part: dict) -> list:
        method = part["method"]
        name, amount, kind, what = self.due()
        guide = self.T(WAIT[method][self.lang == "en"], bold=True, where="pay_wait의 안내")
        row = Row(
            self.T(f"{name}, {METHODS[method][self.lang]}", where="pay_wait의 방법"),
            self.money(amount, kind, what, where="pay_wait의 낼 돈", lock="amount"), gap=20, wrap=True,
        )
        return [(Col(guide, row, gap=14), False)]

    def receipt(self, part: dict) -> list:
        """결제가 끝난 뒤의 내역. 주문 내역과 승인된 결제를 쪽을 넘기며 보여 주고, 낸 돈은 늘 밑에 둔다."""
        order = self.order
        blocks = [(self.line_row(line, f"receipt {line.line_id}번 줄", press=False), True) for line in order.lines]
        for seq, payment in enumerate(order.payments):
            if payment.status != APPROVED:
                continue
            where = f"receipt 결제 {seq + 1}"
            name = f"{METHODS[payment.method][self.lang]} {self.word('approval')} {payment.approval_no}"
            row = Split(self.T(name, where=f"{where}의 이름"), self.money(payment.amount, "payment", seq, where=f"{where}의 값"))
            blocks.append((Box(row, pad=(ROW_PAD, 28), cls="line", stretch=True, lock="lines", where=where), True))
        total = Split(self.T(self.word("paid_done"), bold=True, nowrap=True),
                      self.money(order.total(), "total", "", where="receipt의 합계", lock="total"))
        blocks.append((Box(total, pad=(0, 28), stretch=True, where="receipt의 합계 줄"), False))
        return blocks

    def face(self, part: dict) -> list:
        mood = part.get("mood", "idle")
        return [(Col(Icon(f"eyes-{mood}", 760, 360, fg="onface", cls="eyes", label=mood), center=True), False)]

    # 틀이 놓는 것

    def pager_width(self, pages: int) -> int:
        words = [self.word("prev"), self.word("next"), f"{pages}/{pages}"]
        return math.ceil(max(text_width(word, self.F0, bold=True) for word in words)) + 2 * PAGER_PAD

    def put_pager(self, cv: Canvas, x: int, y: int, w: int, h: int, page: int, pages: int) -> None:
        def arrow(key: str, icon: str, to: int) -> Box:
            body = Col(Icon(icon, 56, 36), Text(self.word(key), self.F0, bold=True, nowrap=True), gap=0, center=True)
            return Box(body, pad=(8, 0), min_w=w, min_h=PAGER_BUTTON_H, cls="btn", fill="paper", center=True,
                       act=f"page:{to}", key=key, label=f"{self.word(key)}, {self.word('page', i=to + 1)}", where=f"쪽 넘기기의 {key}")

        if page > 0:
            cv.place(arrow("prev", "up", page - 1), x, y, w, PAGER_BUTTON_H, "pager.prev")
        if page < pages - 1:
            cv.place(arrow("next", "down", page + 1), x, y + h - PAGER_BUTTON_H, w, PAGER_BUTTON_H, "pager.next")
        count = Text(f"{page + 1}/{pages}", self.F0, bold=True, nowrap=True, align="center", where="쪽 넘기기의 쪽수")
        cv.place(count, x, y + (h - line_px(self.F0)) // 2, w, line_px(self.F0), "pager.count")

    def bar(self, cv: Canvas, width: int, height: int) -> None:
        """잠긴 줄. 설계서에 무엇이 적혀 있든 주문의 상태만 보고 놓는다."""
        order = self.order
        status = order.status if order is not None else None
        cv.add(Item("box", 0, height - BAR_H, width, BAR_H, cls="bar", bg="bar"))
        saved, cv.bg = cv.bg, "bar"

        def button(key: str, label_key: str = "") -> Box:
            text = Text(self.word(key), self.F0, bold=True, nowrap=True)
            return Box(text, pad=(0, 26), min_h=BAR_BUTTON_H, cls="btn", fill="paper", act=key, key=key, lock=key,
                       center=True, label=self.word(label_key or key), where=f"잠긴 줄의 {self.word(key)}")

        keys = []
        if status == ORDERING:
            keys += ["home", "cancel"]
        elif status == PAYING:
            keys += ["cancel"]
        buttons = Row(*[button(key) for key in keys], button("staff", "staff_long"), gap=16)
        y = height - BAR_H + (BAR_H - BAR_BUTTON_H) // 2
        left_w, _ = buttons.size(width)
        cv.place(buttons, MARGIN, y, left_w, BAR_BUTTON_H, "bar.buttons")

        if order is not None and status in (ORDERING, PAYING, PAID):
            room = width - 2 * MARGIN - left_w - 16

            def total(with_word: bool):
                amount = Text(won(order.total(), self.lang), self.F0, bold=True, nowrap=True, fg="price",
                              amount=("total", "", order.total()), lock="total", where="잠긴 줄의 합계")
                body = Row(Text(self.word("total"), self.F0, nowrap=True) if with_word else None, amount, gap=20)
                if status == ORDERING:  # 주문 중에는 눌러서 담은 것을 본다
                    return Box(body, pad=(0, 26), min_h=BAR_BUTTON_H, cls="btn", fill="paper", act="cart", key="total",
                               center=True, label=f"{self.word('total')} {won(order.total(), self.lang)}",
                               where="잠긴 줄의 합계")
                return Box(body, pad=(0, 26), min_h=BAR_BUTTON_H, center=True, where="잠긴 줄의 합계")

            node = total(True)
            if node.size(room)[0] > room:
                node = total(False)
            w, _ = node.size(room)
            if w > room:
                cv.short.append(f"잠긴 줄: 합계에 {w}이 필요한데 {room}뿐임")
            cv.place(node, width - MARGIN - w, y, w, BAR_BUTTON_H, "bar.total")
        cv.bg = saved
