"""대본대로 누르는 손님. 채점 문제에 적힌 차례대로 말하고, 누르고, 카드를 댄다.

사람처럼 화면에 있는 것만 누른다. 누를 곳이 지금 쪽에 없으면 쪽 넘기기를 눌러 찾아가고,
어느 쪽에도 없으면 거기서 멈춘다(Stuck). 멈춘 문제는 틀린 것으로 채점된다.

문제의 차례(turns)에 쓸 수 있는 것
    {"say": "안 매운 거 뭐 있어요?"}   말한다
    {"touch": "add:M012"}             누른다. 틀이 누를 곳마다 적어 둔 일(act)을 적는다
    {"present": true}                 카드나 휴대폰을 댄다
"""

from __future__ import annotations

from typing import Callable

from core.frame import fill
from core.menu import Menu
from core.pay import VirtualPay
from core.table import Table, TableError


class Stuck(Exception):
    """대본대로 할 수 없었다. 누를 곳이 화면에 없었거나, 문제가 잘못 적혔다."""


def seat(problem: dict, menu: Menu, maker: Callable | None = None) -> Table:
    """문제의 시작 상태대로 테이블을 차린다. 메뉴판은 문제마다 따로 베껴 써서 서로 섞이지 않는다."""
    start = problem.get("start", {})
    menu = Menu(menu.to_dict())
    changes = start.get("menu", {})
    for menu_id, price in changes.get("price", {}).items():
        menu.set_price(menu_id, price)
    for menu_id in changes.get("sold_out", []):
        menu.set_sold_out(menu_id, True)
    for menu_id in changes.get("back", []):
        menu.set_sold_out(menu_id, False)

    table = Table(menu, number=start.get("table", 1), maker=maker, gateway=VirtualPay(start.get("pay", [])))
    table.start()
    for line in start.get("cart", []):
        table.order.add_item(line["menu_id"], line.get("qty", 1), line.get("options"))
    if start.get("style"):
        table.tools.set_style(**start["style"])
    table.touch("home")  # 담은 것과 화면 설정이 보이게 다시 띄운다
    screen = start.get("screen", "menu_list")
    if screen == "cart":
        table.touch("cart")
    elif screen != "menu_list":
        raise Stuck(f"시작 화면 {screen!r}은(는) 차릴 수 없음. menu_list나 cart만 됨")
    return table


def find_page(table: Table, act: str) -> int | None:
    """그 누를 곳이 있는 쪽. 지금 쪽부터 본다."""
    for page in [table.page] + [p for p in range(table.pages) if p != table.page]:
        if fill(table.spec, table.menu, table.order, page=page).target(act) is not None:
            return page
    return None


def press(table: Table, act: str) -> dict:
    """누른다. 다른 쪽에 있으면 쪽 넘기기를 한 번씩 눌러 그 쪽까지 간다."""
    page = find_page(table, act)
    if page is None:
        raise Stuck(f"{table.spec.get('screen')} 화면에 누를 곳 {act!r}이(가) 없음")
    while table.page != page:
        table.touch(f"page:{table.page + (1 if page > table.page else -1)}")
    return table.touch(act)


def play(table: Table, turns: list[dict], after: Callable[[Table, dict], None] | None = None) -> None:
    """차례대로 한다. 차례 하나가 끝날 때마다 after(테이블, 그 차례의 기록)를 부른다."""
    for i, turn in enumerate(turns):
        try:
            if "say" in turn:
                done = table.hear(turn["say"])
            elif "touch" in turn:
                done = press(table, turn["touch"])
            elif turn.get("present"):
                done = table.present()
            else:
                raise Stuck(f"모르는 차례 {turn!r}. say, touch, present 가운데 하나")
        except TableError as error:
            raise Stuck(f"{i + 1}번째 차례 {turn!r}: {error}") from error
        except Stuck as error:
            raise Stuck(f"{i + 1}번째 차례: {error}") from error
        if after is not None:
            after(table, done)
