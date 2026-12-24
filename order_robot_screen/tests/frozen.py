"""BUILD 01의 화면을 얼려 둔다. 틀이나 자리 계산을 고친 뒤에도 화면이 그대로인지 여기에 견준다.

    uv run python -m tests.frozen save     # 지금의 화면을 tests/frozen_build01.json에 떠 둔다
    uv run python -m tests.frozen check    # 떠 둔 것과 지금을 견준다

떠 두는 화면은 네 묶음이다.

    golden   기본 화면의 모든 상황(두 언어, 모든 쪽)과 손으로 적은 설계서. 처음 떠 둔 434쪽과 같은 것
    corner   위의 묶음이 가 보지 못한 곳. 나눠 내는 중의 안내, 개수가 끝까지 찬 줄, 한 개뿐인 줄,
             혼자 내는 결제, 합계가 길어서 잠긴 줄의 "합계"라는 말이 빠지는 주문,
             건네는 말에 채운 낸 돈({paid}), 그림이 없는 분류의 메뉴
    pointed  위의 설계서마다, 가리킬 수 있는 이름을 하나씩 가리킨 화면
    random   아무렇게나 지은 설계서 1,500장. 틀이 받지 않는 설계서는 받지 않은 까닭을 적어 둔다

쪽마다 HTML, 놓인 것의 모든 칸, 모자란 곳, 잠긴 것, 글에 채운 금액, 쪽수를 지문 하나로 줄여서 적는다.
메뉴판이나 기본 화면의 설계서를 일부러 바꿨다면 지문도 달라진다. 그때는 save --again으로 다시 뜬다.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from dataclasses import dataclass, fields
from functools import lru_cache
from pathlib import Path

from core.draw import html
from core.frame import Screen
from core.layout import Item
from core.menu import Menu
from core.order import MAX_QTY, Order, OrderError
from core.pay import VirtualPay
from core.screens import samples
from core.spec import LANGS, SpecError, point_names
from tests import situations as S

FILE = Path(__file__).with_name("frozen_build01.json")
FIRST = Path(__file__).resolve().parent.parent / "out" / "golden_build01.json"  # 처음 떠 둔 434쪽. 없어도 된다
SEED = 20261224
RANDOM_SPECS = 1500
BIG_TOTAL = 1_300_000  # 이만큼이면 한국어 화면의 잠긴 줄에서 "합계"라는 말이 빠진다
NEW_CATEGORY, NEW_MENU = "dessert", "M900"  # 그림(draw.ICONS의 cat-...)이 없는 분류와 그 메뉴
ITEM_FIELDS = [field.name for field in fields(Item)]


@dataclass(frozen=True)
class Page:
    name: str
    group: str  # golden, corner, pointed, random
    screen: Screen


def hand(menu: Menu) -> list[tuple[str, dict, Order | None]]:
    """손으로 적은 설계서. 글자 크기와 그림과 언어를 바꿔 가며 부품을 모두 써 본다."""
    out = []
    for lang in LANGS:
        for scale in (1.0, 1.3, 1.5):
            for pictures in (False, True):
                style = {"text_scale": scale, "per_page": 3 if scale > 1 else 6, "lang": lang, "pictures": pictures}
                tag = f"{lang} {scale} {'그림' if pictures else '글'}"
                order = S.ordering(menu)
                cards = [{"part": "menu_card", "menu_id": i} for i in ("M001", "M012", "M007", "M021", "M014", "M018", "M022")]
                out.append((f"list {tag}", {"screen": "menu_list", "say": "드시고 싶은 것을 눌러 주세요. 합계는 {total}.", "style": style,
                                            "parts": cards + [{"part": "pager"}], "point_at": "M012"}, order))
                out.append((f"compare {tag}", {"screen": "menu_list", "style": style,
                                               "parts": [{"part": "compare", "menu_ids": ["M010", "M011", "M001"]},
                                                         {"part": "notice", "text": "지금 {count}개 담았어요."}]}, order))
                out.append((f"detail {tag}", {"screen": "menu_detail", "say": "닭갈비예요.", "style": style,
                                              "parts": [{"part": "menu_detail", "menu_id": "M004", "desc": True}], "point_at": "add"}, order))
                out.append((f"detail sold {tag}", {"screen": "menu_detail", "style": style,
                                                   "parts": [{"part": "menu_detail", "menu_id": "M001", "desc": True}]}, order))
                out.append((f"cart {tag}", {"screen": "cart", "say": "담은 것이 맞는지 봐 주세요.", "style": style,
                                            "parts": [{"part": "cart"}, {"part": "pager"}], "point_at": "confirm"}, order))
                out.append((f"edit {tag}", {"screen": "cart", "style": style,
                                            "parts": [{"part": "qty", "line_id": 3}, {"part": "option_picker", "line_id": 3, "group": "G01"},
                                                      {"part": "option_picker", "line_id": 3, "group": "G04"}]}, order))
                out.append((f"ask {tag}", {"screen": "ask", "style": style,
                                           "parts": [{"part": "ask", "question": "어느 것으로 드릴까요?", "answers": ["김치찌개", "된장찌개", "둘 다"]},
                                                     {"part": "notice", "text": "합계는 {total}이에요."}], "point_at": "total"}, order))
                out.append((f"pay {tag}", {"screen": "pay_methods", "style": style,
                                           "parts": [{"part": "pay_methods"}, {"part": "split"}]}, S.confirmed(menu)))
                out.append((f"pay split {tag}", {"screen": "pay_methods", "style": style,
                                                 "parts": [{"part": "pay_methods"}, {"part": "split"}]}, S.paying(menu, 3)))
                out.append((f"wait {tag}", {"screen": "pay_wait", "style": style,
                                            "parts": [{"part": "pay_wait", "method": "mobile"}]}, S.paying(menu)))
                out.append((f"receipt {tag}", {"screen": "receipt", "style": style,
                                               "parts": [{"part": "receipt"}, {"part": "pager"}]}, S.paid(menu)))
        for mood in ("idle", "moving", "happy"):
            out.append((f"face {mood} {lang}", {"screen": "face", "style": {"lang": lang},
                                                "parts": [{"part": "face", "mood": mood},
                                                          {"part": "notice", "text": "3번 테이블로 가는 중이에요."}]}, None))
        out.append((f"empty cart {lang}", {"screen": "cart", "style": {"lang": lang}, "parts": [{"part": "cart"}]}, Order(menu, table=1)))
    return out


def rows(menu: Menu) -> list[tuple[str, dict, Order | None]]:
    """golden 묶음의 (이름, 설계서, 주문). 기본 화면의 상황을 두 언어로, 그 뒤에 손으로 적은 설계서."""
    out = []
    for lang in LANGS:
        out += [(f"sample {lang} {name}", spec, order) for name, spec, order in samples(menu, lang)]
    return out + hand(menu)


def big_order(menu: Menu) -> Order:
    """합계가 BIG_TOTAL을 넘는 주문."""
    order = S.ordering(menu)
    for line in order.lines:
        order.set_qty(line.line_id, MAX_QTY)
    for item in menu.items():
        if order.total() >= BIG_TOTAL:
            break
        try:
            order.add_item(item.id, MAX_QTY)
        except OrderError:  # 품절인 메뉴는 건너뛴다
            continue
    assert order.total() >= BIG_TOTAL, "메뉴판이 바뀌어 큰 합계를 만들지 못함"
    return order


def new_category(menu: Menu) -> Menu:
    """그림이 없는 분류와 그 분류의 메뉴가 하나 더 있는 메뉴판. 가게가 분류를 새로 만들면 이렇게 된다."""
    data = menu.to_dict()
    data["categories"].append({"id": NEW_CATEGORY, "ko": "후식", "en": "Desserts"})
    data["items"].append({"id": NEW_MENU, "ko": "팥빙수", "en": "Red bean shaved ice", "category": NEW_CATEGORY, "price": 7000})
    return Menu(data)


def corners(menu: Menu) -> list[tuple[str, dict, Order | None]]:
    """golden 묶음이 가 보지 못한 곳. 주문이 다른 메뉴판을 들고 있으면 그 메뉴판으로 그린다."""
    out = []
    other = new_category(menu)
    for lang in LANGS:
        style = {"lang": lang}
        methods = {"screen": "pay_methods", "style": style, "parts": [{"part": "pay_methods"}, {"part": "split"}]}
        order = S.paying(menu, 3)
        order.pay(VirtualPay(), "card")  # 한 사람이 내고 나면 사람 수를 고르는 버튼 대신 안내가 나온다
        out.append((f"corner split notice {lang}", methods, order))
        order = S.ordering(menu)
        order.set_qty(3, MAX_QTY)
        out.append((f"corner qty max {lang}", {"screen": "cart", "style": style, "parts": [{"part": "qty", "line_id": 3}]}, order))
        order = S.ordering(menu)
        order.set_qty(1, 1)
        out.append((f"corner qty one {lang}", {"screen": "cart", "style": style, "parts": [{"part": "qty", "line_id": 1}]}, order))
        order = S.paying(menu, 1)
        out.append((f"corner single share {lang}", {"screen": "pay_wait", "style": style,
                                                    "parts": [{"part": "pay_wait", "method": "card"}]}, order))
        out.append((f"corner single share methods {lang}", methods, order))
        order = big_order(menu)
        out.append((f"corner big total {lang}", {"screen": "menu_list", "style": style,
                                                 "parts": [{"part": "menu_card", "menu_id": "M012"}]}, order))
        out.append((f"corner big total cart {lang}", {"screen": "cart", "style": style,
                                                      "parts": [{"part": "cart"}, {"part": "pager"}]}, order))
        thanks = "We received {paid}. Thank you." if lang == "en" else "{paid} 받았어요. 고맙습니다."
        out.append((f"corner paid blank {lang}", {"screen": "receipt", "say": thanks, "style": style,
                                                  "parts": [{"part": "receipt"}, {"part": "pager"}]}, S.paid(menu)))
        cards = [{"part": "menu_card", "menu_id": menu_id} for menu_id in (NEW_MENU, "M012")]
        out.append((f"corner no picture {lang}", {"screen": "menu_list", "style": {**style, "pictures": True}, "parts": cards},
                    Order(other, table=1)))
    return out


@lru_cache(maxsize=1)
def _all() -> tuple[tuple[Page, ...], dict[str, str]]:
    """모든 쪽과, 틀이 받지 않은 설계서의 까닭. 한 번만 만들어 시험들이 나눠 쓴다."""
    menu = Menu.from_file()
    pages: list[Page] = []

    def shoot(name: str, group: str, spec: dict, order: Order | None) -> None:
        using = order.menu if order is not None else menu
        pages.extend(Page(f"{name} #{n}", group, screen) for n, screen in enumerate(S.all_pages(spec, using, order)))

    base = rows(menu)
    for name, spec, order in base:
        shoot(name, "golden", spec, order)
    for name, spec, order in corners(menu):
        shoot(name, "corner", spec, order)
    for name, spec, order in base:
        for point in sorted(point_names(spec)):
            shoot(f"{name} -> {point}", "pointed", {**spec, "point_at": point}, order)
    refused: dict[str, str] = {}
    rng = random.Random(SEED)
    for i in range(RANDOM_SPECS):
        spec, order = S.random_spec(rng, menu)
        try:
            shoot(f"random {i:04d}", "random", spec, order)
        except SpecError as error:  # 형식에 맞지 않거나, 그 주문으로는 띄울 수 없는 화면
            # 까닭을 찾는 차례는 돌릴 때마다 달라질 수 있어서(spec.py가 집합을 돈다) 가나다순으로 적는다
            refused[f"random {i:04d}"] = "; ".join(sorted(error.problems))
    names = [page.name for page in pages] + list(refused)
    assert len(names) == len(set(names)), "이름이 같은 쪽이 있음"
    return tuple(pages), refused


def pages(group: str | None = None) -> list[Page]:
    """얼려 둘 쪽. group을 적으면 그 묶음만."""
    return [page for page in _all()[0] if group is None or page.group == group]


def refused() -> dict[str, str]:
    """틀이 받지 않은 아무렇게나 지은 설계서. 이름: 까닭"""
    return dict(_all()[1])


def digest(screen: Screen) -> str:
    """화면 한 쪽의 지문. HTML, 놓인 것의 모든 칸, 모자란 곳, 잠긴 것, 글에 채운 금액, 쪽수."""
    facts = [
        html(screen, title="g"),
        [[getattr(item, name) for name in ITEM_FIELDS] for item in screen.items],
        screen.short, list(screen.need), [list(amount) for amount in screen.said], screen.pages,
        screen.page, screen.say, screen.kind, screen.lang, screen.scale,
    ]
    return hashlib.sha1(json.dumps(facts, ensure_ascii=False).encode("utf-8")).hexdigest()


def frozen() -> dict[str, str]:
    """지금의 지문. 이름: 지문. 받지 않은 설계서는 받지 않은 까닭의 지문."""
    now = {page.name: digest(page.screen) for page in pages()}
    for name, why in refused().items():
        now[name] = hashlib.sha1(f"refused {why}".encode("utf-8")).hexdigest()
    return now


def first_facts(screen: Screen) -> dict:
    """처음 떠 둔 434쪽(out/golden_build01.json)이 쪽마다 적어 둔 것."""
    return {
        "html": hashlib.sha1(html(screen, title="g").encode("utf-8")).hexdigest(),
        "amounts": sorted(map(repr, screen.amounts)), "locked": screen.locked, "need": list(screen.need), "short": screen.short,
        "targets": [[t.act, t.key, t.label, t.x, t.y, t.w, t.h] for t in screen.targets],
        "texts": [[t.text, t.x, t.y, t.w, t.h, t.size, t.bold] for t in screen.texts], "say": screen.say, "pages": screen.pages,
    }


def differences(old: dict, now: dict) -> list[str]:
    return [name for name in sorted(set(old) | set(now)) if old.get(name) != now.get(name)]


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("save", "check") or set(argv[1:]) - {"--again"}:
        print(__doc__)
        return 2
    now = frozen()
    counts = ", ".join(f"{group} {len(pages(group))}쪽" for group in ("golden", "corner", "pointed", "random"))
    counts += f", 받지 않은 설계서 {len(refused())}장"
    if argv[0] == "save":
        if FIRST.exists():  # 처음 떠 둔 것이 있으면 golden 묶음이 그것과 같을 때만 뜬다
            mine = {page.name: first_facts(page.screen) for page in pages("golden")}
            bad = differences(json.loads(FIRST.read_text(encoding="utf-8")), mine)
            if bad:
                print(f"뜨지 않음: 처음 떠 둔 {FIRST.name}과 다른 쪽이 {len(bad)}쪽 있음. {bad[:5]}")
                return 1
            print(f"처음 떠 둔 {FIRST.name}의 {len(mine)}쪽과 같음")
        if FILE.exists() and "--again" not in argv[1:]:
            print(f"뜨지 않음: {FILE.name}이 이미 있음. 일부러 다시 뜨려면 --again을 붙임")
            return 1
        FILE.write_text(json.dumps(now, ensure_ascii=False, indent=0), encoding="utf-8", newline="\n")
        print(f"{len(now)}가지를 떠 둠({counts}) -> {FILE}")
        return 0
    if not FILE.exists():
        print(f"{FILE.name}이 없음. 먼저 save로 떠 둠")
        return 1
    bad = differences(json.loads(FILE.read_text(encoding="utf-8")), now)
    for name in bad[:12]:
        print("다름:", name)
    print(f"{len(now)}가지({counts}) 가운데 다른 것 {len(bad)}가지" + ("" if bad else ". BUILD 01의 화면은 그대로입니다."))
    return 1 if bad else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
