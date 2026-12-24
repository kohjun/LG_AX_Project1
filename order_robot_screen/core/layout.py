"""화면 위의 자리를 계산한다.

틀(frame.py)이 부품을 상자와 글로 쌓으면, 여기서 크기를 재고 자리를 정한다.
결과는 Item의 목록이고 모든 값은 화면의 픽셀이다. 글의 줄을 나누는 곳도 여기서 정하므로,
그리는 쪽(draw.py)은 계산 없이 그 자리에 놓기만 한다. 그래서 브라우저 없이도 넘침을 알 수 있다.

쌓는 조각은 size(쓸 수 있는 폭) -> (폭, 높이)와 put(그릴 곳, x, y, 폭, 높이)를 가진다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from core.textsize import criteria, text_width, wrap


def line_px(size: int) -> int:
    """그 글꼴 크기의 한 줄 높이."""
    return round(size * criteria()["font"]["line_ratio"])


@dataclass
class Item:
    """화면에 놓인 것 하나."""

    kind: str  # "box" 상자, "button" 누를 곳, "text" 글 한 줄, "icon" 그림
    x: int
    y: int
    w: int
    h: int
    cls: str = ""  # 모양의 이름
    text: str = ""
    size: int = 0  # 글꼴 크기
    bold: bool = False
    align: str = "left"
    fg: str = ""  # 글이나 그림의 색 이름
    bg: str = ""  # 그 밑에 깔린 바탕의 색 이름
    need_w: int = 0  # 글이 실제로 차지하는 폭. w보다 크면 넘친 것
    icon: str = ""
    act: str = ""  # 누르면 일어나는 일
    key: str = ""  # point_at으로 가리킬 때의 이름
    label: str = ""  # 읽어 주는 이름
    owner: int = -1  # 이것을 품은 누를 곳의 번호
    where: str = ""  # 사람에게 알려 줄 자리의 이름
    amount: tuple | None = None  # 금액이면 (종류, 무엇, 값)
    lock: str = ""  # 잠긴 것이면 그 이름
    pointed: bool = False


class Canvas:
    """놓인 것을 모으는 곳."""

    def __init__(self, point: str | None = None, gutter_x: int = -1):
        self.items: list[Item] = []
        self.short: list[str] = []  # 자리가 모자란 곳
        self.bg = "paper"
        self.owner = -1
        self.point = point
        self.on_point = False
        self.gutter_x = gutter_x  # 이 x에서 시작하는 상자를 가리킬 때만 왼쪽 여백에 화살표를 둔다
        self.roots: list[tuple[str, object, int, int]] = []  # (역할, 쌓은 것, 첫 Item의 번호, 끝 번호)

    def add(self, item: Item) -> int:
        self.items.append(item)
        return len(self.items) - 1

    def place(self, node, x: int, y: int, w: int, h: int, role: str) -> None:
        """틀이 놓는 덩어리를 놓으면서, 무엇을 어느 Item부터 어느 Item까지 놓았는지 적어 둔다."""
        start = len(self.items)
        node.put(self, x, y, w, h)
        self.roots.append((role, node, start, len(self.items)))

    def ink(self, fg: str) -> str:
        """가리키는 곳은 바탕이 밝아지므로 흰 글을 짙은 글로 바꾼다."""
        return "ink" if self.on_point and fg == "onfill" else fg


class Text:
    def __init__(self, text: str, px: int, *, bold=False, fg="ink", align="left", nowrap=False,
                 where="", amount: tuple | None = None, lock=""):
        self.text, self.px, self.bold, self.fg, self.align, self.nowrap = str(text), px, bold, fg, align, nowrap
        self.where, self.amount, self.lock = where, amount, lock

    def _lines(self, avail: int) -> list[str]:
        return [self.text] if self.nowrap else wrap(self.text, self.px, avail, self.bold)

    def size(self, avail: int) -> tuple[int, int]:
        lines = self._lines(avail)
        return math.ceil(max(text_width(line, self.px, self.bold) for line in lines)), len(lines) * line_px(self.px)

    def put(self, cv: Canvas, x: int, y: int, w: int, h: int) -> None:
        height = line_px(self.px)
        for i, line in enumerate(self._lines(w)):
            cv.add(Item(
                "text", x, y + i * height, w, height, text=line, size=self.px, bold=self.bold, align=self.align,
                fg=cv.ink(self.fg), bg=cv.bg, need_w=math.ceil(text_width(line, self.px, self.bold)),
                owner=cv.owner, where=self.where, amount=self.amount, lock=self.lock,
            ))


class Icon:
    def __init__(self, name: str, w: int, h: int, *, fg="ink", label="", cls=""):
        self.name, self.w, self.h, self.fg, self.label, self.cls = name, w, h, fg, label, cls

    def size(self, avail: int) -> tuple[int, int]:
        return self.w, self.h

    def put(self, cv: Canvas, x: int, y: int, w: int, h: int) -> None:
        cv.add(Item("icon", x, y, self.w, self.h, icon=self.name, fg=cv.ink(self.fg), bg=cv.bg,
                    owner=cv.owner, label=self.label, cls=self.cls))


class Row:
    """옆으로 늘어놓는다. wrap이면 자리가 모자랄 때 다음 줄로 넘긴다."""

    def __init__(self, *children, gap=16, wrap=False, line_gap=8):
        self.children = [child for child in children if child is not None]
        self.gap, self.wrap, self.line_gap = gap, wrap, line_gap

    def _pack(self, avail: int) -> list[list[tuple]]:
        lines, current, used = [], [], 0
        for child in self.children:
            w, h = child.size(avail)
            need = w + (self.gap if current else 0)
            if self.wrap and current and used + need > avail:
                lines.append(current)
                current, used, need = [], 0, w
            current.append((child, w, h))
            used += need
        if current:
            lines.append(current)
        return lines

    def size(self, avail: int) -> tuple[int, int]:
        lines = self._pack(avail)
        if not lines:
            return 0, 0
        width = max(sum(w for _, w, _ in line) + self.gap * (len(line) - 1) for line in lines)
        height = sum(max(h for _, _, h in line) for line in lines) + self.line_gap * (len(lines) - 1)
        return width, height

    def put(self, cv: Canvas, x: int, y: int, w: int, h: int) -> None:
        for line in self._pack(w):
            height = max(h for _, _, h in line)
            cx = x
            for child, cw, ch in line:
                child.put(cv, cx, y + (height - ch) // 2, cw, ch)
                cx += cw + self.gap
            y += height + self.line_gap


class Lead:
    """앞에 작은 것을 하나 두고, 나머지 폭을 뒤의 것이 쓴다."""

    def __init__(self, first, rest, gap=20):
        self.first, self.rest, self.gap = first, rest, gap

    def _parts(self, avail: int):
        fw, fh = self.first.size(avail)
        rest_avail = max(avail - fw - self.gap, 1)
        rw, rh = self.rest.size(rest_avail)
        return fw, fh, rest_avail, rw, rh

    def size(self, avail: int) -> tuple[int, int]:
        fw, fh, _, rw, rh = self._parts(avail)
        return fw + self.gap + rw, max(fh, rh)

    def put(self, cv: Canvas, x: int, y: int, w: int, h: int) -> None:
        fw, fh, rest_avail, _, rh = self._parts(w)
        height = max(fh, rh)
        self.first.put(cv, x, y + (height - fh) // 2, fw, fh)
        self.rest.put(cv, x + fw + self.gap, y + (height - rh) // 2, rest_avail, rh)


class Split:
    """왼쪽과 오른쪽 끝으로 가른다. 오른쪽은 제 폭만큼, 왼쪽은 남은 폭을 쓴다.

    stack이면, 왼쪽이 남은 폭에 들어가지 않을 때 오른쪽을 아랫줄로 내린다.
    """

    def __init__(self, left, right, gap=24, middle=False, stack=False, line_gap=8):
        self.left, self.right, self.gap, self.middle = left, right, gap, middle
        self.stack, self.line_gap = stack, line_gap

    def _parts(self, avail: int):
        rw, rh = self.right.size(avail)
        left_avail = max(avail - rw - self.gap, 1)
        lw, lh = self.left.size(left_avail)
        stacked = self.stack and lw > left_avail
        if stacked:
            left_avail = avail
            lw, lh = self.left.size(avail)
        return rw, rh, left_avail, lw, lh, stacked

    def size(self, avail: int) -> tuple[int, int]:
        rw, rh, _, lw, lh, stacked = self._parts(avail)
        if stacked:
            return max(avail, lw, rw), lh + self.line_gap + rh
        return max(avail, lw + self.gap + rw), max(lh, rh)

    def put(self, cv: Canvas, x: int, y: int, w: int, h: int) -> None:
        rw, rh, left_avail, _, lh, stacked = self._parts(w)
        if stacked:
            self.left.put(cv, x, y, left_avail, lh)
            self.right.put(cv, x + w - rw, y + lh + self.line_gap, rw, rh)
            return
        height = max(lh, rh) if self.middle else 0  # middle이면 둘의 가운데를 맞춘다
        self.left.put(cv, x, y + max(height - lh, 0) // 2, left_avail, lh)
        self.right.put(cv, x + w - rw, y + max(height - rh, 0) // 2, rw, rh)


class Col:
    """아래로 쌓는다."""

    def __init__(self, *children, gap=12, center=False):
        self.children = [child for child in children if child is not None]
        self.gap, self.center = gap, center

    def size(self, avail: int) -> tuple[int, int]:
        sizes = [child.size(avail) for child in self.children]
        if not sizes:
            return 0, 0
        return max(w for w, _ in sizes), sum(h for _, h in sizes) + self.gap * (len(sizes) - 1)

    def put(self, cv: Canvas, x: int, y: int, w: int, h: int) -> None:
        for child in self.children:
            cw, ch = child.size(w)
            if self.center:
                child.put(cv, x + (w - cw) // 2, y, cw, ch)
            else:
                child.put(cv, x, y, w, ch)
            y += ch + self.gap


class Cols:
    """같은 폭의 칸으로 나눈다. 높이는 가장 큰 칸에 맞춘다."""

    def __init__(self, *children, gap=16):
        self.children, self.gap = list(children), gap

    def _width(self, avail: int) -> int:
        return (avail - self.gap * (len(self.children) - 1)) // len(self.children)

    def size(self, avail: int) -> tuple[int, int]:
        width = self._width(avail)
        return avail, max(child.size(width)[1] for child in self.children)

    def put(self, cv: Canvas, x: int, y: int, w: int, h: int) -> None:
        width = self._width(w)
        for i, child in enumerate(self.children):
            child.put(cv, x + i * (width + self.gap), y, width, h)


class Box:
    """테두리나 바탕이 있는 상자. act가 있으면 누를 곳이다."""

    def __init__(self, child, *, pad=(12, 24), cls="", fill="", act="", key="", label="", stretch=False,
                 min_w=0, min_h=0, center=False, top=False, lock="", where=""):
        self.child, self.pad, self.cls, self.fill, self.act, self.key = child, pad, cls, fill, act, key
        self.label, self.stretch, self.min_w, self.min_h = label, stretch, min_w, min_h
        self.center, self.top, self.lock, self.where = center, top, lock, where

    def size(self, avail: int) -> tuple[int, int]:
        pad_y, pad_x = self.pad
        cw, ch = self.child.size(max(avail - 2 * pad_x, 1))
        width = max(cw + 2 * pad_x, self.min_w)
        if self.stretch:
            width = max(width, avail)
        return width, max(ch + 2 * pad_y, self.min_h)

    def put(self, cv: Canvas, x: int, y: int, w: int, h: int) -> None:
        pad_y, pad_x = self.pad
        if not self.stretch:
            w = min(w, self.size(w)[0])
        pointed = bool(self.act) and cv.point is not None and cv.point in (self.key, self.act)
        index = cv.add(Item(
            "button" if self.act else "box", x, y, w, h, cls=self.cls, act=self.act, key=self.key,
            label=self.label, lock=self.lock, where=self.where or self.label, pointed=pointed,
            bg="point" if pointed else (self.fill or cv.bg),
        ))
        saved = cv.bg, cv.owner, cv.on_point
        if self.fill:
            cv.bg = self.fill
        if pointed:
            cv.bg, cv.on_point = "point", True
        if self.act:
            cv.owner = index
        inner_w, inner_h = w - 2 * pad_x, h - 2 * pad_y
        cw, ch = self.child.size(max(inner_w, 1))
        if cw > inner_w or ch > inner_h:
            cv.short.append(f"{self.where or self.label or self.cls}: {cw}x{ch}이 필요한데 {inner_w}x{inner_h}뿐임")
        cx = x + pad_x + ((inner_w - cw) // 2 if self.center else 0)
        cy = y + pad_y + (0 if self.top else (inner_h - ch) // 2)
        self.child.put(cv, cx, cy, cw if self.center else inner_w, ch)
        cv.bg, cv.owner, cv.on_point = saved
        if pointed:
            # 가리키는 곳은 색만이 아니라 화살표로도 알린다. 왼쪽 여백에서 시작하는 줄이면 여백에 두고,
            # 아니면 왼쪽 테두리에 걸쳐 둔다. 옆의 것과는 16픽셀 넘게 떨어져 있어 15픽셀은 밖으로 나가도 닿지 않는다
            if x == cv.gutter_x:
                cv.add(Item("icon", x - 42, y + (h - 48) // 2, 34, 48, icon="point", fg="ink", bg=cv.bg))
            else:
                cv.add(Item("icon", x - 15, y + (h - 42) // 2, 30, 42, icon="point", fg="ink", bg=cv.bg))
