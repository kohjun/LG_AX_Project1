"""React에 넘기는 view. 놓인 것이 모두 한 번씩 들어가고, 금액과 잠긴 것은 틀이 쓴 그대로이며, 자리는 들어 있지 않다.

얼려 둔 쪽(tests/frozen.py) 전부로 본다. 쪽과 view는 한 번만 만들어 시험들이 나눠 쓴다.
"""

import copy
import json
import math
import os
import re
from collections import Counter, defaultdict
from functools import lru_cache

import pytest

import show_face
from core import draw, frame, view
from core.layout import Box, Canvas, Col, Cols, Icon, Item, Lead, Row, Split, Text
from core.menu import Menu
from core.spec import PARTS, SCREENS
from core.textsize import criteria, font_px, text_width
from tests import frozen
from tests.situations import ordering


@lru_cache(maxsize=1)
def shots() -> list[tuple[frozen.Page, dict]]:
    """얼려 둔 쪽마다 그 view. of()가 한 쪽에서라도 ViewDrift를 내면 여기서 멈춘다."""
    return [(page, view.of(page.screen)) for page in frozen.pages()]


def trees(v: dict) -> list[dict]:
    """view에 든 나무들을 그리는 차례대로."""
    out = [v["say"]] + [block for run in v["area"] for block in run["blocks"]]
    if v["pager"]:
        out += [v["pager"][name] for name in ("prev", "next", "count")]
    return [tree for tree in out + [v["bar"]["buttons"], v["bar"]["total"]] if tree is not None]


def nodes(tree: dict):
    """나무의 조각을 그리는 차례대로. 가리키는 화살표는 {"k": "pointer"}로 내놓는다."""
    yield tree
    kind = tree["k"]
    if kind == "box":
        yield from nodes(tree["child"])
        if tree["pointer"]:
            yield {"k": "pointer", **tree["pointer"]}
    elif kind in ("row", "col", "cols"):
        for child in tree["children"]:
            yield from nodes(child)
    elif kind == "split":
        yield from nodes(tree["left"])
        yield from nodes(tree["right"])
    elif kind == "lead":
        yield from nodes(tree["first"])
        yield from nodes(tree["rest"])


def leaves(v: dict, *kinds: str) -> list[dict]:
    """view의 조각 가운데 그 종류인 것. 그리는 차례대로."""
    return [node for tree in trees(v) for node in nodes(tree) if node["k"] in kinds]


def squeeze(text: str) -> str:
    return "".join(text.split())


@lru_cache(maxsize=1)
def pairs() -> dict[str, list[tuple[dict, int, int]]]:
    """얼려 둔 쪽마다 matched(). 쪽의 이름: (잎, 처음, 끝)의 목록. 한 번만 만든다."""
    return {page.name: matched(v, page.screen.items) for page, v in shots()}


def matched(v: dict, items: list[Item]) -> list[tuple[dict, int, int]]:
    """view의 잎마다 그 잎이 가져간 Item의 자리. (잎, 처음, 끝). view.py의 걷기와 따로 적었다.

    잎들이 그리는 차례대로 Item을 하나씩 가져간다. 잠긴 줄의 바탕은 나무 밖에 있어서 {"k": "bar"}라는 잎으로 내놓는다.
    """
    bar = v["bar"]["buttons"]
    out, at = [], 0
    for tree in trees(v):
        if tree is bar:
            assert (items[at].kind, items[at].cls) == ("box", "bar")
            out.append(({"k": "bar"}, at, at + 1))
            at += 1
        for node in nodes(tree):
            start = at
            if node["k"] == "text":  # 글은 줄마다 Item이 하나다
                want, got = squeeze(node["text"]), None
                while got != want:
                    assert items[at].kind == "text" and want.startswith(got or "")
                    got = (got or "") + squeeze(items[at].text)
                    at += 1
            elif node["k"] in ("icon", "pointer"):
                assert items[at].kind == "icon"
                at += 1
            elif node["k"] == "box":
                assert items[at].kind in ("box", "button")
                at += 1
            else:
                continue
            out.append((node, start, at))
    return out


def told(taken: list[tuple[dict, int, int]], items: list[Item]) -> list[list]:
    """잎의 목록을 view.facts 없이 적는다. 잎마다 제가 가져간 Item(matched의 결과)에서 한 칸씩 읽는다."""
    out: list[list] = []
    buttons: dict[int, int] = {}  # 누를 곳인 Item의 번호: 목록에서의 번호
    for _, start, end in taken:
        first = items[start]
        owner = buttons[first.owner] if first.owner >= 0 else -1
        if first.kind == "text":
            lines = items[start:end]
            assert all((line.where, line.lock, line.amount, line.fg, line.size, line.bold, line.align, line.owner)
                       == (first.where, first.lock, first.amount, first.fg, first.size, first.bold, first.align, first.owner)
                       for line in lines)
            out.append(["text", "".join(squeeze(line.text) for line in lines), first.where, first.lock,
                        list(first.amount) if first.amount else None, first.fg, first.size, first.bold, first.align, owner])
        elif first.kind == "icon":
            out.append(["icon", first.icon, first.fg, first.label, first.cls, owner])
        else:
            if first.kind == "button":
                buttons[start] = len(out)
            out.append([first.kind, first.cls, first.act, first.key, first.label, first.lock, first.where, first.pointed])
    return out


def test_every_item_is_drawn_exactly_once():
    """of()는 얼려 둔 어느 쪽에서도 멈추지 않고, view의 잎은 놓인 것(Item)과 하나도 남김없이 짝이 맞는다."""
    assert len(shots()) == len(frozen.pages()) > 5000
    for page, v in shots():
        items, taken = page.screen.items, pairs()[page.name]
        assert taken[0][1] == 0 and taken[-1][2] == len(items), page.name
        assert all(end == start for (_, _, end), (_, start, _) in zip(taken, taken[1:])), page.name  # 빈틈도 겹침도 없다
        drawn = Counter(node["k"] for node, _, _ in taken)
        placed = Counter(item.kind for item in items)
        assert drawn["bar"] == 1 and drawn["box"] + 1 == placed["box"] + placed["button"], page.name
        assert drawn["icon"] + drawn["pointer"] == placed["icon"], page.name
        assert len(taken) == len(v["expect"]), page.name  # 잎 하나에 목록의 한 줄


# 잎의 목록에서 한 줄의 모양. 종류 뒤에 오는 칸들의 형
FACT = {
    "box": (str, str, str, str, str, str, bool),
    "button": (str, str, str, str, str, str, bool),
    "text": (str, str, str, (list, type(None)), str, int, bool, str, int),
    "icon": (str, str, str, str, int),
}


def test_the_view_says_what_the_screen_says():
    """브라우저가 견줄 잎의 목록(expect)은 놓인 것(Item)을 한 칸도 빼지 않고 적은 것이다. view.facts를 믿지 않고 따로 적어 견준다."""
    owned = 0
    for page, v in shots():
        screen = page.screen
        assert v["expect"] == told(pairs()[page.name], screen.items), page.name
        assert view.facts_of(v) == view.facts(screen) == v["expect"], page.name
        for index, fact in enumerate(v["expect"]):
            assert all(isinstance(value, kind) and (kind is not int or type(value) is int)
                       for value, kind in zip(fact[1:], FACT[fact[0]], strict=True)), (page.name, fact)
            if fact[0] in ("text", "icon") and fact[-1] != -1:  # 품은 누를 곳은 앞에 나온 버튼이다
                assert 0 <= fact[-1] < index and v["expect"][fact[-1]][0] == "button", page.name
                owned += 1
        assert (v["v"], v["screen"], v["lang"], v["scale"]) == (view.VERSION, screen.kind, screen.lang, screen.scale)
        assert (v["page"], v["pages"], v["center"]) == (screen.page, screen.pages, screen.pages == 1)
        assert v["stage"] == {"w": screen.width, "h": screen.height}
        assert (v["need"], v["locked"], v["short"]) == (list(screen.need), screen.locked, screen.short)
        assert [tuple(amount) for amount in v["said"]] == screen.said
        shown = [tuple(node["amount"]) for node in leaves(v, "text") if node["amount"]]
        assert shown + [tuple(amount) for amount in v["said"]] == screen.amounts, page.name
        assert v["probe"] == view.probe()
    assert owned > 40000  # 버튼 안에 든 글과 그림
    rules = criteria()["screen"]
    assert shots()[0][1]["stage"] == {"w": rules["width_px"], "h": rules["height_px"]}


# 틀의 조각: view에서의 이름
KINDS = {Text: "text", Icon: "icon", Box: "box", Row: "row", Col: "col", Cols: "cols", Split: "split", Lead: "lead"}
INSIDE = {"child", "children", "left", "right", "first", "rest"}  # 안에 든 조각을 담는 칸
FROM_ITEMS = {"text": {"line", "fg", "owned"}, "icon": {"fg", "owned"}, "box": {"where", "pointed", "pointer"}}  # 놓을 때 정해지는 칸


def built(node, tree: dict, seen: dict, arrow: bool = False) -> None:
    """틀이 쌓은 조각과 view의 조각을 함께 내려가며, 칸마다 값과 형이 같은지 본다. arrow는 쪽 넘기기의 버튼."""
    kind = KINDS[type(node)]
    assert tree["k"] == kind
    if kind == "text":
        same = {"text": node.text, "px": node.px, "bold": bool(node.bold), "align": node.align, "nowrap": bool(node.nowrap),
                "where": node.where, "lock": node.lock, "amount": list(node.amount) if node.amount else None}
    elif kind == "icon":
        same = {"name": node.name, "use": node.name if node.name in draw.ICONS else "cat-other", "w": node.w, "h": node.h,
                "label": node.label, "cls": node.cls}
    elif kind == "box":
        assert not arrow or node.min_w > 0  # 틀이 계산한 쪽 넘기기의 폭은 나무에만 있고 view에는 0으로 간다
        same = {"button": bool(node.act), "cls": node.cls, "pad": list(node.pad), "stretch": bool(node.stretch),
                "center": bool(node.center), "top": bool(node.top), "minW": 0 if arrow else node.min_w, "minH": node.min_h,
                "act": node.act, "key": node.key, "label": node.label, "lock": node.lock}
        built(node.child, tree["child"], seen)
    elif kind == "row":
        same = {"gap": node.gap, "wrap": bool(node.wrap), "lineGap": node.line_gap}
    elif kind == "col":
        same = {"gap": node.gap, "center": bool(node.center)}
    elif kind == "cols":
        same = {"gap": node.gap}
    elif kind == "split":
        same = {"gap": node.gap, "middle": bool(node.middle), "stack": bool(node.stack), "lineGap": node.line_gap}
        built(node.left, tree["left"], seen)
        built(node.right, tree["right"], seen)
    else:
        same = {"gap": node.gap}
        built(node.first, tree["first"], seen)
        built(node.rest, tree["rest"], seen)
    if kind in ("row", "col", "cols"):
        for child, inner in zip(node.children, tree["children"], strict=True):
            built(child, inner, seen)
    # 칸마다 틀의 나무나 Item 가운데 한 곳에 견준다. 견주지 않는 칸은 없다
    assert set(same) | FROM_ITEMS.get(kind, set()) | (INSIDE & set(view.FIELDS[kind])) == set(view.FIELDS[kind]), kind
    for name, value in same.items():
        assert tree[name] == value and type(tree[name]) is type(value), (kind, name, tree[name], value)
        seen[f"{kind}.{name}"].add(repr(value))


def test_the_view_keeps_what_the_frame_built():
    """자리를 잡는 데 쓰는 값(여백, 간격, 최소 크기, 늘림, 가운데, 줄바꿈, 글, 그림의 크기)은 틀이 쌓은 나무의 값 그대로다.

    이 값들은 잎의 목록(expect)에 없어서 브라우저가 견주지 못한다. 그래서 여기서 칸마다 견준다.
    """
    seen = defaultdict(set)
    for page, v in shots():
        screen, items = page.screen, page.screen.items
        for (role, node, _, _), tree in zip(screen.roots, trees(v), strict=True):
            built(node, tree, seen, arrow=role in ("pager.prev", "pager.next"))
        for node, start, end in pairs()[page.name]:
            first = items[start]
            if node["k"] == "text":
                lines = items[start:end]
                assert {line.h for line in lines} == {node["line"]} and node["fg"] == first.fg, page.name
                assert node["owned"] is (first.owner >= 0), page.name
                if node["nowrap"]:  # 줄을 나누지 않는 글(금액은 모두 그렇다)은 빈칸까지 그대로다
                    assert [line.text for line in lines] == [node["text"]], page.name
            elif node["k"] == "icon":
                assert (node["w"], node["h"], node["fg"]) == (first.w, first.h, first.fg), page.name
                assert node["owned"] is (first.owner >= 0), page.name
            elif node["k"] == "box":
                assert (node["where"], node["pointed"]) == (first.where, first.pointed), page.name
                assert (node["pointer"] is None) == (not first.pointed), page.name
    # 값이 하나뿐이어서 무엇을 적어도 맞는 칸이 아니다
    varied = {name for name, values in seen.items() if len(values) > 1}
    assert varied >= {
        "text.text", "text.px", "text.bold", "text.align", "text.nowrap", "icon.use", "icon.w", "icon.h", "box.pad", "box.stretch",
        "box.center", "box.top", "box.minW", "box.minH", "row.gap", "row.wrap", "row.lineGap", "col.gap", "col.center",
        "split.middle", "split.stack", "lead.gap",
    }
    assert "'cat-other'" in seen["icon.use"]  # 그림이 없는 분류


def test_money_and_locks_are_marked_and_keep_their_types():
    """금액은 틀이 쓴 글과 (종류, 무엇, 값) 그대로 글 조각에 붙어 있고, JSON을 거쳐도 정수와 글자가 바뀌지 않는다."""
    types = {"price": str, "extra": str, "total": str, "line": int, "share": int, "payment": int}
    seen = Counter()
    for page, v in shots():
        screen = page.screen
        money = [item for item in screen.items if item.amount]
        marked = [node for node in leaves(v, "text") if node["amount"]]
        assert len(marked) == len(money), page.name
        # 브라우저가 받는 것은 JSON을 거친 것이다
        sent = json.loads(json.dumps({"money": [[node["text"], node["amount"]] for node in marked], "said": v["said"]},
                                     ensure_ascii=False))
        for (text, amount), item in zip(sent["money"], money):
            kind, what, value = amount
            assert amount == list(item.amount) and text == item.text, page.name
            assert type(what) is types[kind] is type(item.amount[1]) and type(value) is int, page.name
            seen[kind] += 1
        for kind, what, value in sent["said"]:
            assert kind in ("total", "remaining", "paid") and what == "" and type(value) is int, page.name
            seen[f"said {kind}"] += 1
        # 잠긴 것의 이름은 상자와 글에 붙어 있고, 그 잎이 가져간 Item에 적힌 것과 차례까지 같다
        locks = [node["lock"] for node in leaves(v, "box", "text") if node["lock"]]
        placed = [screen.items[start].lock for node, start, _ in pairs()[page.name] if node["k"] in ("box", "text")]
        assert locks == [lock for lock in placed if lock], page.name
        assert sorted(set(locks)) == v["locked"] == screen.locked, page.name
        assert set(v["need"]) <= set(v["locked"]), page.name
    # 여섯 가지 금액과, 글에 채운 세 가지 금액이 모두 나온다
    assert set(seen) == set(types) | {"said total", "said remaining", "said paid"}


def test_the_view_has_no_coordinates():
    """자리(x, y)는 어디에도 없다. 폭과 높이(w, h)는 그림, 무대, 가리키는 화살표, 글꼴 재기에만 있다."""

    def scan(value, name: str) -> None:
        if isinstance(value, dict):
            assert not {"x", "y", "width", "height"} & set(value), name
            if {"w", "h"} & set(value):
                assert value.get("k") == "icon" or name in ("stage", "pointer", "probe"), name
            for key, inner in value.items():
                if key != "expect":  # 잎의 목록에는 글과 숫자만 있다. 아래에서 따로 본다
                    scan(inner, key)
        elif isinstance(value, list):
            for inner in value:
                scan(inner, name)

    paged = 0
    for page, v in shots():
        scan(v, "view")
        assert all(type(fact) is list and not any(isinstance(value, dict) for value in fact) for fact in v["expect"])
        if v["pager"]:
            arrows = [v["pager"][name] for name in ("prev", "next") if v["pager"][name]]
            assert arrows and all(arrow["minW"] == 0 for arrow in arrows), page.name
            wide = [item.w for item in page.screen.items if item.where.startswith("쪽 넘기기의 ") and item.kind == "button"]
            assert all(w > 0 for w in wide)  # 틀이 계산한 폭은 Item에만 있다
            paged += 1
    assert paged > 100


def test_a_frame_that_draws_outside_the_tree_is_caught(monkeypatch):
    menu = Menu.from_file()
    order = ordering(menu)
    spec = {"screen": "menu_list", "say": "드시고 싶은 것을 눌러 주세요.",
            "parts": [{"part": "menu_card", "menu_id": "M012"}, {"part": "notice", "text": "잠시만요."}]}
    view.of(frame.fill(spec, menu, order))  # 고치지 않은 틀은 그대로 지나간다

    real_bar = frame._Maker.bar

    def bar(self, cv, width, height):  # 잠긴 줄을 놓고 나서 place를 거치지 않고 하나를 더 그리는 틀
        real_bar(self, cv, width, height)
        cv.add(Item("text", 60, 900, 300, 120, text="덤", size=92, fg="ink"))

    with monkeypatch.context() as patch:
        patch.setattr(frame._Maker, "bar", bar)
        screen = frame.fill(spec, menu, order)
        assert screen.items[-1].text == "덤"
        with pytest.raises(view.ViewDrift):
            view.of(screen)
        with pytest.raises(view.ViewDrift):
            view.data(screen)

    real_place = Canvas.place

    def place(self, node, x, y, w, h, role):  # 부품을 place 없이 put으로만 놓는 틀
        if role.startswith("part:"):
            node.put(self, x, y, w, h)
        else:
            real_place(self, node, x, y, w, h, role)

    with monkeypatch.context() as patch:
        patch.setattr(Canvas, "place", place)
        screen = frame.fill(spec, menu, order)
        assert not any(role.startswith("part:") for role, *_ in screen.roots)
        with pytest.raises(view.ViewDrift):
            view.of(screen)

    # 놓은 뒤에 글이 바뀌어도, 잠긴 줄을 놓지 않아도 걸린다
    screen = frame.fill(spec, menu, order)
    next(item for item in screen.items if item.amount).text = "0원"
    with pytest.raises(view.ViewDrift):
        view.of(screen)
    with monkeypatch.context() as patch:
        patch.setattr(frame._Maker, "bar", lambda self, cv, width, height: None)
        patch.setattr(frame, "needed_locks", lambda spec, order, last_page=True: set())
        with pytest.raises(view.ViewDrift):
            view.of(frame.fill(spec, menu, order))

    # 버튼 안의 글이 어느 버튼의 것인지 어긋나도 걸린다
    screen = frame.fill(spec, menu, order)
    inside = next(item for item in screen.items if item.kind == "text" and item.owner >= 0)
    inside.owner = -1
    with pytest.raises(view.ViewDrift):
        view.of(screen)


def other(value):
    """그 칸에 들어갈 수 있는 다른 값."""
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if value in draw.COLORS:
        return "price" if value != "price" else "ink"
    return {"left": "center", "center": "right", "right": "left"}.get(value, value + "?")


def other_amounts(amount: list | None) -> list:
    """금액의 표시를 잘못 적은 것들. 글은 그대로 두고 표시만 바꾼다."""
    if amount is None:
        return [["total", "", 0]]
    kind, what, value = amount
    return [None, [kind, what, value + 1], ["paid" if kind == "total" else "total", what, value],
            [kind, str(what) if isinstance(what, int) else what + "?", value]]  # 줄 번호 3과 글자 "3"은 다르다


def content(node: dict) -> list:
    """조각에 든 잎의 내용. 두 조각의 자리를 바꾸면 달라 보이는지 알아볼 때 쓴다."""
    return [[inner.get(name) for name in ("k", "cls", "act", "label", "where", "text", "amount", "fg", "px", "bold", "name")]
            for inner in nodes(node)]


def test_a_wrong_view_is_noticed():
    """view를 잘못 고치면 잎의 목록(facts_of)이 달라진다. 브라우저는 그린 것에서 같은 목록을 만들어 expect와 견준다.

    잎의 칸을 하나씩 바꿔 보고, 조각을 빼고, 두 번 그리고, 차례를 바꾸고, 버튼 밖으로 꺼내 본다. 어느 것이든 알아채야 한다.
    """
    fields = {"box": ("button", "cls", "act", "key", "label", "lock", "where", "pointed"),
              "text": ("text", "where", "lock", "fg", "px", "bold", "align"), "icon": ("name", "fg", "label", "cls")}
    tried, noticed = Counter(), Counter()
    pages = [(page, v) for page, v in shots() if page.group in ("golden", "corner")]
    for n, (page, shot) in enumerate(pages):
        v, expect = copy.deepcopy(shot), shot["expect"]

        def attempt(name: str) -> None:
            tried[name] += 1
            noticed[name] += view.facts_of(v) != expect

        # 잎의 칸을 하나씩 바꾼다. 어느 잎을 고를지는 쪽마다 돌아가며 정한다
        for kind, names in fields.items():
            found = leaves(v, kind)
            if not found:
                continue
            node = found[n % len(found)]
            for name in names:
                kept = node[name]
                node[name] = other(kept)
                attempt(f"{kind}.{name}")
                node[name] = kept
        texts = leaves(v, "text")
        money = [node for node in texts if node["amount"]]
        for node in [texts[n % len(texts)]] + ([money[n % len(money)]] if money else []):  # 아무 글 하나와 금액 하나
            kept = node["amount"]
            for wrong in other_amounts(kept):
                node["amount"] = wrong
                attempt("text.amount")
            node["amount"] = kept

        # 두 금액을 맞바꾼다. 통째로, 표시만, 글만
        pair = next(((a, b) for i, a in enumerate(money) for b in money[i + 1:]
                     if a["amount"] != b["amount"] and a["text"] != b["text"]), None)
        if pair:
            a, b = pair
            mine, yours = dict(a), dict(b)
            a.update(yours)
            b.update(mine)
            attempt("금액을 통째로 맞바꿈")
            a.update(mine)
            b.update(yours)
            for name, what in (("amount", "금액의 표시만 맞바꿈"), ("text", "금액의 글만 맞바꿈")):
                a[name], b[name] = b[name], a[name]
                attempt(what)
                a[name], b[name] = b[name], a[name]

        # 조각을 빼고, 두 번 그리고, 옆의 것과 차례를 바꾼다
        holders = [node for tree in trees(v) for node in nodes(tree) if node["k"] in ("row", "col", "cols") and node["children"]]
        inside = holders[n % len(holders)]["children"]
        last = inside.pop()
        attempt("조각을 뺌")
        inside += [last, last]
        attempt("조각을 두 번 그림")
        inside.pop()
        inside = next((node["children"] for node in holders
                       if len(node["children"]) > 1 and content(node["children"][0]) != content(node["children"][1])), None)
        if inside:
            inside[0], inside[1] = inside[1], inside[0]
            attempt("차례를 바꿈")
            inside[0], inside[1] = inside[1], inside[0]

        # 잠긴 것의 이름을 다른 잎으로 옮긴다
        boxes = leaves(v, "box")
        locked, free = [node for node in boxes if node["lock"]], [node for node in boxes if not node["lock"]]
        if locked and free:
            free[0]["lock"], locked[0]["lock"] = locked[0]["lock"], ""
            attempt("잠긴 것을 옮김")
            locked[0]["lock"], free[0]["lock"] = free[0]["lock"], ""

        # 버튼 안의 마지막 잎을 버튼 바로 뒤로 꺼낸다. 그리는 차례는 그대로이고, 어느 버튼의 것인지만 달라진다
        for holder in holders:
            at = next((i for i, node in enumerate(holder["children"])
                       if node["k"] == "box" and node["button"] and not node["pointer"] and node["child"]["k"] in ("row", "col", "cols")
                       and len(node["child"]["children"]) > 1 and node["child"]["children"][-1]["k"] in ("text", "icon")), None)
            if at is not None:
                inner = holder["children"][at]["child"]["children"]
                holder["children"].insert(at + 1, inner.pop())
                attempt("버튼 밖으로 꺼냄")
                inner.append(holder["children"].pop(at + 1))
                break

        assert v == shot, page.name  # 바꾼 것은 모두 되돌렸다

    assert noticed == tried
    assert set(tried) == {f"{kind}.{name}" for kind, names in fields.items() for name in names} | {
        "text.amount", "금액을 통째로 맞바꿈", "금액의 표시만 맞바꿈", "금액의 글만 맞바꿈", "조각을 뺌", "조각을 두 번 그림",
        "차례를 바꿈", "잠긴 것을 옮김", "버튼 밖으로 꺼냄"}
    assert all(count > 300 for name, count in tried.items() if name != "버튼 밖으로 꺼냄") and tried["버튼 밖으로 꺼냄"] > 50


def test_blocks_name_their_spec_part_in_any_order():
    """부품의 줄은 놓인 차례대로 묶음(run)이 된다. 놓인 차례가 설계서의 차례와 달라도 묶음은 제 부품을 가리킨다."""
    mixed = Counter()
    for page, v in shots():
        screen = page.screen
        placed = [int(role[5:]) for role, *_ in screen.roots if role.startswith("part:")]
        runs = v["area"]
        assert [run["part"] for run in runs for _ in run["blocks"]] == placed, page.name  # 놓인 줄이 모두 한 번씩
        assert all(a["part"] != b["part"] for a, b in zip(runs, runs[1:])), page.name
        for run in runs:
            assert run["name"] == screen.spec["parts"][run["part"]]["part"] and run["name"] in PARTS, page.name
            assert list(run) == ["part", "name", "blocks"] and run["blocks"]
        order = tuple(run["part"] for run in runs)
        if list(order) != sorted(order):
            mixed[order] += 1
    assert mixed  # 아무렇게나 지은 설계서 가운데 (0, 3, 2)처럼 차례가 뒤바뀐 것이 있다

    # 넘길 수 있는 줄은 첫 줄이 있던 자리에 모이므로, 그 사이에 있던 안내는 뒤로 밀린다
    menu = Menu.from_file()
    picker = {"part": "option_picker", "line_id": 3}
    spec = {"screen": "cart", "parts": [{**picker, "group": "G01"}, {"part": "notice", "text": "잠시만요."}, {**picker, "group": "G04"}]}
    runs = view.of(frame.fill(spec, menu, ordering(menu)))["area"]
    assert [(run["part"], run["name"]) for run in runs] == [(0, "option_picker"), (2, "option_picker"), (1, "notice")]


def test_the_pager_reserve_is_the_frames_pager_width():
    """쪽 넘기기의 폭은 보내지 않는다. 대신 그 폭을 정하는 세 낱말(reserve)을 보내고, 그것으로 틀의 폭이 나오는지 본다."""
    size, seen = font_px(1.0), Counter()
    for page, v in shots():
        screen = page.screen
        if v["pager"] is None:
            assert screen.pages == 1, page.name
            continue
        assert list(v["pager"]) == ["prev", "next", "count", "reserve"] and screen.pages > 1
        reserve = v["pager"]["reserve"]
        assert len(reserve) == 3 and all(type(word) is str for word in reserve), page.name
        assert reserve[:2] == [frame.WORDS["prev"][screen.lang == "en"], frame.WORDS["next"][screen.lang == "en"]]
        count = next(item for item in screen.items if item.where == "쪽 넘기기의 쪽수")
        width = math.ceil(max(text_width(word, size, bold=True) for word in reserve)) + 2 * frame.PAGER_PAD
        assert width == count.w, page.name
        assert (v["pager"]["count"]["px"], v["pager"]["count"]["bold"]) == (size, True)
        assert (v["pager"]["prev"] is None, v["pager"]["next"] is None) == (screen.page == 0, screen.page == screen.pages - 1)
        seen[screen.lang] += 1
    assert seen["ko"] > 100 and seen["en"] > 100


def test_the_pointer_kind_is_the_frames():
    """가리키는 화살표를 왼쪽 여백에 둘지 테두리에 걸칠지는 틀이 정한다. 여백에서 시작하는 상자만 여백에 둔다."""
    kinds, bar_first = Counter(), 0
    for page, v in shots():
        screen = page.screen
        boxes = leaves(v, "box")
        pointed = [item for item in screen.items if item.pointed]
        arrows = [item for item in screen.items if item.icon == "point"]
        marked = [node for node in boxes if node["pointed"]]
        assert len(marked) == len(pointed) == len(arrows), page.name
        assert all(node["pointer"] is None for node in boxes if not node["pointed"])
        for node, item, arrow in zip(marked, pointed, arrows):
            pointer = node["pointer"]
            assert list(pointer) == ["at", "dx", "w", "h"]
            assert pointer["at"] == ("gutter" if item.x == frame.MARGIN else "edge"), page.name
            assert (pointer["dx"], pointer["w"], pointer["h"]) == (arrow.x - item.x, arrow.w, arrow.h), page.name
            kinds[pointer["at"], pointer["dx"], pointer["w"], pointer["h"]] += 1
            bar_first += node is v["bar"]["buttons"]["children"][0] and pointer["at"] == "gutter"
    assert set(kinds) == {("gutter", -42, 34, 48), ("edge", -15, 30, 42)}
    assert bar_first  # 잠긴 줄의 첫 버튼은 여백에서 시작한다


def test_the_css_comes_from_the_same_tables():
    """색, 모양, 틀의 크기, 글의 규칙은 draw.py의 표와 frame.py의 값에서 만든다. 따로 적어 둔 것이 없다."""
    css = view.css()
    found = re.findall(r"^(.+?)\{(.*)\}$", css, re.MULTILINE)
    rules = dict(found)
    assert len(found) == len(rules) == css.count("\n") and ":root" not in css
    assert all(selector == ".face2" or selector.startswith(".face2 ") for selector in rules)

    variables = rules[".face2"].split(";")
    for name, value in draw.COLORS.items():
        assert f"--{name}:{value}" in variables
        assert rules[f'.face2 [data-fg="{name}"]'] == f"color:var(--{name})"
    sizes = {"margin": frame.MARGIN, "edge": frame.EDGE, "gap": frame.GAP, "bar-h": frame.BAR_H,
             "pager-gap": frame.PAGER_GAP, "pager-pad": frame.PAGER_PAD, "pager-button-h": frame.PAGER_BUTTON_H}
    for name, value in sizes.items():
        assert f"--{name}:{value}px" in variables
    assert len(variables) == len(draw.COLORS) + len(sizes)

    # 모양: 표의 낱말이 그대로 들어 있다. 둥근 모서리와 바탕은 상자에, 테두리는 ::after에
    def on(name: str) -> str:
        return ".face2 [data-pointed]" if name == "point" else f'.face2 [data-cls~="{name}"]'

    for name, (shape, bg, line) in draw.SHAPES.items():
        box, edge = rules.get(on(name), "").split(";"), rules.get(on(name) + "::after", "").split(";")
        for part in filter(None, shape.split(";")):
            assert part in (box if part.startswith("border-radius") else edge), name
            assert part not in (edge if part.startswith("border-radius") else box), name
        assert [part for part in box if part.startswith("background")] == (
            [] if not bg else ["background:none"] if bg == "none" else [f"background:var(--{bg})"]), name
        assert [part for part in edge if part.startswith("border-color")] == ([f"border-color:var(--{line})"] if line else []), name
        assert not line or edge[-1].startswith("border-color")  # border 뒤에 적어야 색이 남는다
    shaped = [selector for selector in rules if "[data-cls~=" in selector or "[data-pointed]" in selector]
    assert list(dict.fromkeys(selector.removesuffix("::after") for selector in shaped)) == [on(name) for name in draw.SHAPES]

    # 모양이 붙는 것(data-cls가 있는 것)은 모두 바탕을 지우고 시작하고, 자리를 차지하지 않는 테두리를 ::after로 덧그린다.
    # draw.CSS의 .b{background:none;border:0 solid}와 같은 일이다. 모양의 규칙보다 앞에 있어야 모양이 이것을 덮는다
    every = ".face2 [data-cls]"
    assert rules[every] == "background:none" and "background:none;border:0 solid" in draw.CSS
    assert rules[every + "::after"] == 'content:"";position:absolute;inset:0;border:0 solid;border-radius:inherit;pointer-events:none'
    order = list(rules)
    assert max(order.index(every), order.index(every + "::after")) < min(order.index(selector) for selector in shaped)

    # 실제로 나오는 모양의 조합마다, CSS를 적힌 차례대로 덮어쓴 결과가 draw.paint와 같다
    def painted(cls: str, pointed: bool) -> tuple[str, str]:
        bg = line = "?"  # 브라우저가 처음에 칠하는 것은 알 수 없다. 버튼이면 회색이다
        for selector in [every, every + "::after"] + shaped:
            name = "" if selector.startswith(every) else "point" if "[data-pointed]" in selector else selector.split('"')[1]
            if name and name not in cls.split() + (["point"] if pointed else []):
                continue
            for part in rules[selector].split(";"):
                if part.startswith("background:"):
                    bg = "" if part == "background:none" else part[len("background:var(--"):-1]
                elif part.startswith("border-color:"):
                    line = part[len("border-color:var(--"):-1]
                elif re.match(r"border(-top|-right|-bottom|-left)?:", part):
                    line = ""  # 선을 한꺼번에 적으면 색이 글자색으로 돌아간다
        return bg, line

    looks = {(item.cls, item.pointed) for page, _ in shots() for item in page.screen.items if item.kind in ("box", "button")}
    assert len(looks) > 10 and any(pointed for _, pointed in looks)
    for cls, pointed in looks:
        assert painted(cls, pointed) == draw.paint(cls, pointed), (cls, pointed)

    # 무대의 바탕과 글의 규칙은 draw.CSS의 것과 같다
    stage = rules[".face2 .stage2"].split(";")
    assert f"font-family:{draw.FONT}" in rules[".face2 .stage2"] and "color:var(--ink)" in stage
    for kind in SCREENS:
        bg = rules.get(f'.face2 .stage2[data-screen="{kind}"]', stage[0])
        assert bg == f"background:var(--{draw.stage_bg(kind)})"
    assert rules[".face2 .tx"] == "font-kerning:none;font-variant-ligatures:none"
    assert all(part in draw.CSS for part in rules[".face2 .tx"].split(";"))
    assert f".t:lang(en){{{rules['.face2 .tx:lang(en)']}}}" in draw.CSS
    assert f".t.bold:lang(en){{{rules['.face2 .tx[data-bold]:lang(en)']}}}" in draw.CSS
    assert f"button.b:focus-visible{{{rules['.face2 button.bx:focus-visible']}}}" in draw.CSS


def test_the_font_probe_is_the_text_table():
    """글꼴을 재 볼 글의 폭은 textsize.py의 표로 계산한 값이다. 브라우저에서 잰 폭이 이와 0.5% 넘게 다르면 BUILD 01로 그린다."""
    assert view.probe() == [
        {"text": view.PROBE_TEXT, "px": view.PROBE_PX, "bold": bold, "w": round(text_width(view.PROBE_TEXT, view.PROBE_PX, bold), 2)}
        for bold in (False, True)
    ]
    assert all(list(entry) == ["text", "px", "bold", "w"] and type(entry["w"]) is float for entry in view.probe())
    # 한글, 숫자, 쉼표, 빈칸, 영어가 모두 들어 있어야 글꼴이 다를 때 폭이 달라진다
    assert re.search(r"[가-힣]", view.PROBE_TEXT) and re.search(r"\d,\d", view.PROBE_TEXT) and re.search(r" [A-Za-z]", view.PROBE_TEXT)
    # 이 컴퓨터의 크롬에서 Noto Sans KR로 잰 폭(2026-12-24). 표가 바뀌어 이보다 0.5% 넘게 벗어나면 화면마다 글꼴이 다르다고 나온다
    for entry, measured in zip(view.probe(), (1129.11, 1170.2)):
        assert abs(entry["w"] - measured) / measured < 0.005


def test_the_view_survives_json_and_has_only_the_documented_fields():
    kinds = Counter()
    for page, v in shots():
        assert json.loads(json.dumps(v, ensure_ascii=False)) == v, page.name
        assert tuple(v) == view.TOP, page.name
        assert list(v["bar"]) == ["buttons", "total"] and list(v["stage"]) == ["w", "h"]
        for tree in trees(v):
            for node in nodes(tree):
                if node["k"] != "pointer":
                    assert tuple(node) == ("k", *view.FIELDS[node["k"]]), page.name
                    kinds[node["k"]] += 1
    assert set(kinds) == set(view.FIELDS)  # 여덟 가지 조각이 모두 나온다

    # 브라우저에 보내는 것. 화면이 같으면 글자 하나까지 같다
    for page, v in shots()[:40]:
        message = view.data(page.screen)
        assert list(message) == ["view", "icons", "stage", "sig"] and message["view"] == v
        assert message["stage"] == draw.piece(page.screen)["stage"]
        assert message["icons"] == {name: list(icon) for name, icon in draw.ICONS.items()} == view.icons()
        assert json.loads(json.dumps(message, ensure_ascii=False)) == message == view.data(page.screen)
    assert len({view.data(page.screen)["sig"] for page, _ in shots()[:40]}) == 40


def test_the_bundle_is_read_only_when_it_is_whole(tmp_path, monkeypatch):
    """빌드한 것이 없거나, 덜 됐거나, view의 판이 다르거나, 도장을 찍은 뒤에 바뀌었으면 None이다. 얼굴 화면이 뜰 때 불리므로 오류를 내지 않는다."""
    dist = tmp_path / "dist"
    monkeypatch.setattr(view, "FACE", tmp_path)
    monkeypatch.setattr(view, "DIST", dist)
    assert view.bundle() is None  # 폴더가 없음
    dist.mkdir()
    js, style = "export default function () {} // 얼굴", ".stage2{display:grid}"
    (dist / "face.js").write_bytes(js.encode("utf-8"))
    (dist / "face.css").write_bytes(style.encode("utf-8"))
    assert view.bundle() is None  # 도장이 없음
    mark = {"v": view.VERSION, "js": show_face.sha256(js.encode("utf-8")), "css": show_face.sha256(style.encode("utf-8")), "tests": 3}
    wrong = ["{", "[]", json.dumps({**mark, "v": view.VERSION + 1}), json.dumps({"v": view.VERSION, "tests": 3}),
             json.dumps({**mark, "js": mark["css"]}), json.dumps({**mark, "css": "0" * 64})]
    for broken in wrong:  # 읽을 수 없거나, 판이 다르거나, 지문이 없거나, 지문이 파일과 다른 도장
        (dist / "stamp.json").write_text(broken, encoding="utf-8")
        assert view.bundle() is None, broken
    (dist / "stamp.json").write_text(json.dumps(mark), encoding="utf-8")
    assert view.bundle() == view.Bundle(js, style, mark)
    (dist / "face.js").write_bytes((js + ";").encode("utf-8"))  # 도장을 찍은 뒤에 바뀐 파일
    assert view.bundle() is None
    (dist / "face.js").write_bytes(js.encode("utf-8"))
    assert view.bundle() == view.Bundle(js, style, mark)
    (dist / "face.css").write_bytes(b"\xff\xfe\xfa")  # UTF-8이 아님
    (dist / "stamp.json").write_text(json.dumps({**mark, "css": show_face.sha256(b"\xff\xfe\xfa")}), encoding="utf-8")
    assert view.bundle() is None

    # 소스의 지문은 소스가 바뀔 때만 바뀐다. Python이 만드는 fixtures와 빌드한 것은 세지 않는다
    empty = view.sources()
    (tmp_path / "src" / "fixtures").mkdir(parents=True)
    (tmp_path / "src" / "fixtures" / "views.json").write_text("{}", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("설정 파일이 아님", encoding="utf-8")
    assert view.sources() == empty and view.source_files() == []
    (tmp_path / "src" / "layout").mkdir()
    (tmp_path / "src" / "layout" / "Box.tsx").write_text("a", encoding="utf-8")
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    one = view.sources()
    assert one != empty and [path.name for path in view.source_files()] == ["package.json", "Box.tsx"]
    assert view.sources() == one
    (tmp_path / "src" / "layout" / "Box.tsx").write_text("b", encoding="utf-8")
    two = view.sources()
    assert two != one
    # 설정 파일은 이름의 꼴로 찾는다. 나중에 설정 파일이 늘어도 지문에 들어간다
    for name in ("package-lock.json", "tsconfig.json", "tsconfig.node.json", "vite.config.ts", "vitest.config.ts", "postcss.config.js"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
        assert view.sources() != two and (tmp_path / name) in view.source_files(), name
        two = view.sources()


def test_a_build_is_stamped_only_after_its_tests(tmp_path, monkeypatch):
    """도장(stamp.json)은 JS 시험을 모두 통과한 빌드에만 찍는다. 시험 뒤에 소스나 fixtures를 고쳤으면 찍지 않는다."""
    face = tmp_path / "face"
    dist, source, test = face / "dist", face / "src" / "Face.tsx", face / "src" / "facts.test.tsx"
    fixtures, report, stamp = face / "src" / "fixtures" / "views.json", face / "node_modules" / ".face" / "tests.json", dist / "stamp.json"
    monkeypatch.setattr(view, "FACE", face)
    monkeypatch.setattr(view, "DIST", dist)
    monkeypatch.setattr(show_face, "FIXTURES", fixtures)
    monkeypatch.setattr(show_face, "REPORT", report)
    monkeypatch.setattr(show_face, "STAMP", stamp)
    monkeypatch.setattr(show_face, "fixtures_text", lambda: "{}")  # 지금 Python이 만드는 fixtures
    passed = {"numPassedTests": 21, "numFailedTests": 0, "numFailedTestSuites": 0, "numPendingTests": 0, "numTodoTests": 0,
              "success": True, "testResults": [{"name": test.as_posix(), "status": "passed"}]}  # vitest는 길을 /로 적는다

    def put(path, text: str, at: int) -> None:
        """그 시각(초)에 쓴 파일."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.utime(path, (at, at))

    def refused(why: str = "") -> bool:
        stamp.unlink(missing_ok=True)
        found = show_face.stamp_problems()
        return show_face.stamp() == 1 and bool(found) and not stamp.exists() and any(why in line for line in found)

    assert refused()  # 아무것도 없음
    put(face / "package.json", "{}", 100)
    put(source, "export {}", 100)
    put(test, "export {}", 100)
    put(fixtures, "{}", 100)
    put(report, json.dumps(passed), 200)
    assert refused("빌드한 파일이 없음")  # 묶은 것이 없음
    put(dist / "face.js", "export default 1 // 얼굴", 300)
    put(dist / "face.css", ".stage2{display:grid}", 300)

    assert show_face.stamp_problems() == [] and show_face.stamp() == 0
    mark = json.loads(stamp.read_text(encoding="utf-8"))
    assert mark == {
        "v": view.VERSION, "src": view.sources(), "fixtures": show_face.sha256(b"{}"),
        "js": show_face.sha256("export default 1 // 얼굴".encode("utf-8")), "css": show_face.sha256(b".stage2{display:grid}"),
        "tests": 21,
    }
    assert view.bundle().stamp == mark

    # 떨어졌거나, 하나도 돌지 않았거나, 건너뛴 것이 있거나, 읽을 수 없는 보고서
    unread = "읽을 수 없음"
    for bad, why in (({**passed, "numFailedTests": 1, "success": False}, "떨어짐"), ({**passed, "numFailedTestSuites": 1}, "떨어짐"),
                     ({**passed, "success": "true"}, "떨어짐"), ({**passed, "numPassedTests": 0}, "하나도 돌지 않음"),
                     ({**passed, "numPassedTests": 20, "numPendingTests": 1}, "건너뛴"), ({**passed, "numTodoTests": 2}, "건너뛴"),
                     ({"success": True}, unread), ({**passed, "numPassedTests": None}, unread),
                     ({key: value for key, value in passed.items() if key != "testResults"}, unread),
                     ({key: value for key, value in passed.items() if key != "numPendingTests"}, unread), ([], unread)):
        put(report, json.dumps(bad), 200)
        assert refused(why), bad
    put(report, "{", 200)
    assert refused(unread)
    report.unlink()
    assert refused("보고서가 없음")
    put(report, json.dumps(passed), 200)
    assert show_face.stamp() == 0

    # 시험 파일을 몇 개만 골라 돌린 보고서, 지금은 없는 시험 파일이 적힌 보고서
    put(face / "src" / "dom.test.ts", "export {}", 100)
    assert refused("돌지 않은 시험 파일")
    (face / "src" / "dom.test.ts").unlink()
    put(report, json.dumps({**passed, "testResults": passed["testResults"] + [{"name": (face / "src" / "old.test.tsx").as_posix()}]}), 200)
    assert refused("지금은 없음")
    put(report, json.dumps(passed), 200)
    assert show_face.stamp() == 0

    put(source, "export {} // 고침", 250)
    assert refused("시험을 돌린 뒤에 바뀐")  # 시험을 돌린 뒤에 고친 소스
    put(source, "export {} // 고침", 100)
    put(face / "vite.gallery.config.ts", "export default {}", 250)
    assert refused("시험을 돌린 뒤에 바뀐")  # 뒤에 생긴 설정 파일
    (face / "vite.gallery.config.ts").unlink()
    put(fixtures, "{}", 250)
    assert refused("시험을 돌린 뒤에 바뀐")  # 시험을 돌린 뒤에 다시 쓴 fixtures
    put(fixtures, '{"v": 0}', 100)
    assert refused("지금 Python이 만드는 것과 다름")  # 시험은 옛 화면으로 돌았다
    put(fixtures, "{}", 100)
    assert show_face.stamp() == 0
    put(source, "export {} // 또 고침", 350)
    put(report, json.dumps(passed), 400)
    assert refused("face.js을(를) 묶은 뒤에 바뀐")  # 시험은 다시 돌렸지만 묶음은 고치기 전의 것
    put(dist / "face.js", "export default 2", 500)
    assert refused("face.css을(를) 묶은 뒤에 바뀐")  # 꾸밈 파일만 옛것
    put(dist / "face.css", ".stage2{display:grid}", 500)
    assert show_face.stamp() == 0
    (dist / "face.css").unlink()
    assert refused("빌드한 파일이 없음")


def test_the_fixtures_are_the_same_every_time():
    """JS 시험이 그려 볼 화면. 고르는 쪽도, 적는 글도 돌릴 때마다 같다."""
    names = [page.name for page in show_face.fixture_pages()]
    groups = Counter(page.group for page in show_face.fixture_pages())
    assert len(names) == len(set(names))
    assert groups["golden"] == len(frozen.pages("golden")) and groups["corner"] == len(frozen.pages("corner"))
    # 가리키는 것의 종류마다, 화살표의 두 자리가 모두 들어 있다
    kinds = {show_face.pointed_kind(page.screen) for page in show_face.fixture_pages() if page.group == "pointed"}
    assert len(kinds) == groups["pointed"] and {at for _, at in kinds} == {"gutter", "edge"}
    assert {kind for kind, _ in kinds} == {"menu_card", "compare", "add", "confirm", "pay", "answer", "page", "home", "cancel", "staff", "cart"}
    assert groups["random"] > 0  # 부품의 차례가 뒤바뀐 쪽

    text = show_face.fixtures_text()
    assert text == show_face.fixtures_text()
    out = json.loads(text)
    assert list(out) == ["fields", "icons", "pages", "parts", "v"] and out["v"] == view.VERSION
    assert out["fields"] == {kind: list(fields) for kind, fields in view.FIELDS.items()}
    assert out["parts"] == list(PARTS) and out["icons"] == view.icons()
    assert [page["name"] for page in out["pages"]] == names
    first = show_face.fixture_pages()[0]
    assert out["pages"][0]["data"] == view.data(first.screen)

    # JS 시험이 지나가야 할 갈림길이 들어 있다: 그림이 없는 분류, 글에 채운 세 가지 금액, 모자란 곳이 있는 화면
    sent = [page["data"]["view"] for page in out["pages"]]
    assert any(node["use"] != node["name"] for v in sent for node in leaves(v, "icon"))
    assert {kind for v in sent for kind, _, _ in v["said"]} == {"total", "remaining", "paid"}
    assert any(v["short"] for v in sent) and any(not v["short"] for v in sent)
