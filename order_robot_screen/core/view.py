"""화면을 React가 그릴 수 있는 JSON 하나(view)로 바꾼다.

    view = of(screen)        # 자리가 없는 나무. 틀이 쌓은 그대로다
    message = data(screen)   # 브라우저에 보내는 것. view와, React가 못 그릴 때 보여 줄 BUILD 01의 무대

틀(frame.py)이 쌓은 나무를 Screen.items와 발을 맞춰 걷는다. Item 하나하나를 나무의 잎과 짝지으며 가므로
모든 Item이 꼭 한 번씩 view에 들어간다. 짝이 맞지 않으면 ViewDrift로 멈추고, 그때는 BUILD 01의 그림을 쓴다.

view에는 x, y가 없고 계산한 폭과 높이도 없다. 자리는 브라우저가 CSS로 정한다. 픽셀 숫자는 나무에 적힌
설계값(여백, 간격, 최소 크기, 그림 크기, 글꼴 크기, 화살표의 자리)뿐이다.
금액과 잠긴 것은 틀이 쓴 그대로 옮긴다. 여기서는 금액을 만들지도, 더하지도, 다듬지도 않는다.

색(가리키는 곳에서 바뀐 글자색 포함), 자리의 이름, 가리킴, 버튼 안에 있는가는 나무가 아니라 Item에서 읽는다.
그 값들은 놓을 때 정해지기 때문이다.

마지막으로 잎을 차례대로 적은 목록(facts)을 두 번 만든다. 한 번은 Item만 보고, 한 번은 view만 보고.
둘이 같아야 view를 내보낸다. 브라우저도 그린 것에서 같은 목록을 만들어 view의 expect와 견준다.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import NamedTuple

from core import draw, frame
from core.frame import Screen
from core.layout import Box, Col, Cols, Icon, Item, Lead, Row, Split, Text
from core.spec import SCREENS
from core.textsize import text_width

VERSION = 1  # view의 모양이 바뀌면 올린다. face/src/types.ts의 VERSION과 같아야 한다

# 나무의 조각마다 들어가는 칸. 조각의 종류는 "k"에 적는다(여기에는 적지 않았다)
FIELDS: dict[str, tuple[str, ...]] = {
    "text": ("text", "px", "line", "bold", "fg", "align", "nowrap", "where", "lock", "amount", "owned"),
    "icon": ("name", "use", "w", "h", "fg", "label", "cls", "owned"),
    "box": ("button", "cls", "pad", "stretch", "center", "top", "minW", "minH", "act", "key", "label", "where",
            "lock", "pointed", "pointer", "child"),
    "row": ("gap", "wrap", "lineGap", "children"),
    "col": ("gap", "center", "children"),
    "cols": ("gap", "children"),
    "split": ("gap", "middle", "stack", "lineGap", "left", "right"),
    "lead": ("gap", "first", "rest"),
}
# view의 맨 바깥 칸
TOP = ("v", "screen", "lang", "scale", "stage", "page", "pages", "center", "say", "area", "pager", "bar",
       "need", "locked", "said", "short", "expect", "probe")

FACE = Path(__file__).resolve().parent.parent / "face"  # React 쪽 소스와 빌드한 것
DIST = FACE / "dist"
CONFIGS = ("package.json", "package-lock.json", "tsconfig*.json", "*.config.*")  # face 바로 아래의 설정 파일

PROBE_TEXT = "비빔밥 9,000원 Bibimbap"  # 브라우저의 글꼴이 textsize.py의 표와 같은지 재 볼 글
PROBE_PX = 100


class ViewDrift(AssertionError):
    """틀이 쌓은 나무와 놓인 것(Item)이 어긋난다. 틀을 고치고 여기를 함께 고치지 않았을 때 난다."""


class Bundle(NamedTuple):
    """빌드한 React 화면."""

    js: str
    css: str
    stamp: dict


def of(screen: Screen) -> dict:
    """화면의 view. 나무와 Item이 어긋나면 ViewDrift."""
    items = screen.items
    say, runs, pager, bar = None, [], {}, {}
    covered, loose, bar_at = 0, [], None
    for role, node, start, end in screen.roots:
        if not covered <= start <= end <= len(items):
            raise ViewDrift(f"{role}: 놓은 덩어리의 차례가 어긋남")
        loose += range(covered, start)
        walk = _Walk(items, start, end)
        tree = walk.node(node)
        if walk.at != end:
            raise ViewDrift(f"{role}: 나무에 없는 Item이 {end - walk.at}개 놓임")
        covered = end
        if role == "say" and say is None and tree["k"] == "box":
            say = tree
        elif role.startswith("part:"):
            n = int(role[5:])
            if runs and runs[-1]["part"] == n:
                runs[-1]["blocks"].append(tree)
            else:  # 한 부품의 줄이 떨어져 놓일 수도 있다. 그때는 묶음이 둘이 된다
                runs.append({"part": n, "name": screen.spec["parts"][n]["part"], "blocks": [tree]})
        elif role in ("pager.prev", "pager.next") and role[6:] not in pager and tree["k"] == "box":
            tree["minW"] = 0  # 쪽 넘기기의 폭은 계산한 값이라 보내지 않는다. 브라우저가 reserve의 낱말로 정한다
            pager[role[6:]] = tree
        elif role == "pager.count" and "count" not in pager and tree["k"] == "text":
            pager["count"] = tree
        elif role == "bar.buttons" and "buttons" not in bar and tree["k"] == "row":
            bar["buttons"], bar_at = tree, start
        elif role == "bar.total" and "total" not in bar and tree["k"] == "box":
            bar["total"] = tree
        else:
            raise ViewDrift(f"{role}: 모르는 역할이거나, 두 번 놓였거나, 모양이 다름")
    loose += range(covered, len(items))

    # 어느 덩어리에도 들지 않은 Item은 잠긴 줄의 바탕 하나뿐이고, 잠긴 줄의 버튼 바로 앞에 있다
    if "buttons" not in bar:
        raise ViewDrift("잠긴 줄의 버튼이 없음")
    for index in loose:
        item = items[index]
        if not (item.kind == "box" and item.cls == "bar" and index == bar_at - 1):
            raise ViewDrift(f"나무 밖에 놓인 Item: {item.kind} {item.cls or item.text or item.icon}")
    if len(loose) != 1:
        raise ViewDrift("잠긴 줄의 바탕이 없음")
    if pager and "count" not in pager:
        raise ViewDrift("쪽 넘기기에 쪽수가 없음")

    english = screen.lang == "en"
    expect = facts(screen)
    view = {
        "v": VERSION,
        "screen": screen.kind,
        "lang": screen.lang,
        "scale": float(screen.scale),
        "stage": {"w": screen.width, "h": screen.height},
        "page": screen.page,
        "pages": screen.pages,
        "center": screen.pages == 1,  # 한 쪽뿐이면 부품을 위아래 가운데에 둔다
        "say": say,
        "area": runs,
        "pager": {
            "prev": pager.get("prev"), "next": pager.get("next"), "count": pager["count"],
            # 쪽 넘기기의 폭을 정하는 세 낱말. frame._Maker.pager_width와 같은 것
            "reserve": [frame.WORDS["prev"][english], frame.WORDS["next"][english], f"{screen.pages}/{screen.pages}"],
        } if pager else None,
        "bar": {"buttons": bar["buttons"], "total": bar.get("total")},
        "need": list(screen.need),
        "locked": screen.locked,
        "said": [list(amount) for amount in screen.said],
        "short": list(screen.short),
        "expect": expect,
        "probe": probe(),
    }
    told = facts_of(view)
    if told != expect:
        at = next((i for i, (a, b) in enumerate(zip(told, expect)) if a != b), min(len(told), len(expect)))
        raise ViewDrift(f"view가 화면과 다름: {at}번째 잎부터")
    return view


def facts(screen: Screen) -> list[list]:
    """화면에 놓인 것을 차례대로 적은 목록. Screen.items만 본다. 글은 줄을 이어 붙여 하나로 적는다.

        상자     ["box" 또는 "button", 모양, 누르면 일어나는 일, 이름, 읽어 주는 이름, 잠긴 것, 자리, 가리킴]
        글       ["text", 빈칸을 뺀 글, 자리, 잠긴 것, 금액 또는 None, 색, 글꼴 크기, 굵게, 맞춤, 품은 누를 곳]
        그림     ["icon", 그림의 이름, 색, 읽어 주는 이름, 모양, 품은 누를 곳]

    "품은 누를 곳"은 그 글이나 그림을 품은 버튼이 이 목록에서 몇 번째인가이다. 버튼 안이 아니면 -1.
    그래서 글이 제 버튼 밖으로 나가면, 그리는 차례가 그대로여도 목록이 달라진다.
    """
    out: list[list] = []
    buttons: dict[int, int] = {}  # 누를 곳인 Item의 번호: 이 목록에서의 번호

    def owner(item: Item) -> int:
        if item.owner < 0:
            return -1
        if item.owner not in buttons:
            raise ViewDrift(f"누를 곳이 아닌 것에 들어 있는 Item: {item.text or item.icon}")
        return buttons[item.owner]

    last = None
    for index, item in enumerate(screen.items):
        if item.kind == "text":
            same = (item.where, item.lock, item.amount, item.fg, item.size, item.bold, item.align, item.owner, item.x)
            if last == (same, item.y):  # 바로 윗줄에서 이어지는 줄
                out[-1][1] += _squeeze(item.text)
            else:
                out.append(["text", _squeeze(item.text), item.where, item.lock, _amount(item.amount), item.fg,
                            item.size, item.bold, item.align, owner(item)])
            last = (same, item.y + item.h)
            continue
        last = None
        if item.kind == "icon":
            out.append(["icon", item.icon, item.fg, item.label, item.cls, owner(item)])
        elif item.kind in ("box", "button"):
            if item.kind == "button":
                buttons[index] = len(out)
            out.append([item.kind, item.cls, item.act, item.key, item.label, item.lock, item.where, item.pointed])
        else:
            raise ViewDrift(f"모르는 종류의 Item: {item.kind}")
    return out


def facts_of(view: dict) -> list[list]:
    """같은 목록을 view만 보고 적는다. facts(screen)과 같아야 한다."""
    out: list[list] = []

    def go(node: dict | None, owner: int = -1) -> None:
        """owner는 이 조각을 품은 가장 가까운 버튼이 목록에서 몇 번째인가. 없으면 -1"""
        if node is None:
            return
        kind = node["k"]
        if kind == "text":
            out.append(["text", _squeeze(node["text"]), node["where"], node["lock"], _amount(node["amount"]), node["fg"],
                        node["px"], node["bold"], node["align"], owner])
        elif kind == "icon":
            out.append(["icon", node["name"], node["fg"], node["label"], node["cls"], owner])
        elif kind == "box":
            index = len(out)
            out.append(["button" if node["button"] else "box", node["cls"], node["act"], node["key"], node["label"],
                        node["lock"], node["where"], node["pointed"]])
            go(node["child"], index if node["button"] else owner)
            if node["pointer"]:  # 가리키는 화살표는 상자의 속을 다 그린 뒤에 놓인다. 어느 버튼에도 들지 않는다
                out.append(["icon", "point", "ink", "", "", -1])
        elif kind in ("row", "col", "cols"):
            for child in node["children"]:
                go(child, owner)
        elif kind == "split":
            go(node["left"], owner)
            go(node["right"], owner)
        elif kind == "lead":
            go(node["first"], owner)
            go(node["rest"], owner)
        else:
            raise ViewDrift(f"모르는 조각: {kind}")

    go(view["say"])
    for run in view["area"]:
        for block in run["blocks"]:
            go(block)
    if view["pager"]:
        for name in ("prev", "next", "count"):
            go(view["pager"][name])
    out.append(["box", "bar", "", "", "", "", "", False])  # 잠긴 줄의 바탕
    go(view["bar"]["buttons"])
    go(view["bar"]["total"])
    return out


def data(screen: Screen) -> dict:
    """브라우저에 보내는 것. 화면이 같으면 언제나 같은 것이 나온다. 그래서 1초마다 다시 보내도 React는 다시 그리지 않는다."""
    view = of(screen)
    stage = draw.piece(screen)["stage"]
    text = json.dumps(view, ensure_ascii=False, sort_keys=True) + stage
    return {"view": view, "icons": icons(), "stage": stage, "sig": hashlib.md5(text.encode("utf-8")).hexdigest()}


def icons() -> dict[str, list[str]]:
    """그림. 이름: [그림판 크기, 그림]. 코드에 적힌 것만 있고 설계서의 글은 들어가지 않는다."""
    return {name: [box, shape] for name, (box, shape) in draw.ICONS.items()}


def probe() -> list[dict]:
    """글꼴을 재 볼 글과, textsize.py의 표로 계산한 폭. 브라우저에서 잰 폭이 이와 다르면 글꼴이 다른 것이다."""
    return [{"text": PROBE_TEXT, "px": PROBE_PX, "bold": bold, "w": round(text_width(PROBE_TEXT, PROBE_PX, bold), 2)}
            for bold in (False, True)]


def css() -> str:
    """React 화면의 색, 모양, 틀의 크기, 글의 규칙. 모두 draw.py의 표와 frame.py의 값에서 만든다.

    변수는 .face2에 둔다. 이 CSS는 그림자 뿌리(shadow root) 안에 들어가서 :root가 없다.
    자리를 잡는 규칙은 여기에 없고 face/src/face.css에 있다.
    """
    sizes = {
        "margin": frame.MARGIN, "edge": frame.EDGE, "gap": frame.GAP, "bar-h": frame.BAR_H,
        "pager-gap": frame.PAGER_GAP, "pager-pad": frame.PAGER_PAD, "pager-button-h": frame.PAGER_BUTTON_H,
    }
    variables = [f"--{name}:{value}" for name, value in draw.COLORS.items()]
    variables += [f"--{name}:{value}px" for name, value in sizes.items()]
    rules = [f".face2{{{';'.join(variables)}}}"]

    # 무대의 바탕과 글. draw.CSS의 #stage, .t, button.b와 같은 값이다
    plain = draw.stage_bg("")  # 얼굴이 아닌 화면의 바탕
    stage = [f"background:var(--{plain})"] + [part for part in _rule("#stage").split(";") if part.startswith("color:")]
    rules.append(f".face2 .stage2{{{';'.join(stage)};font-family:{draw.FONT}}}")
    for kind in SCREENS:
        if draw.stage_bg(kind) != plain:
            rules.append(f'.face2 .stage2[data-screen="{kind}"]{{background:var(--{draw.stage_bg(kind)})}}')
    width = [part for part in _rule(".t").split(";") if part.startswith(("font-kerning", "font-variant"))]
    rules.append(f".face2 .tx{{{';'.join(width)}}}")  # 글의 폭이 textsize.py의 표와 같으려면 꼭 있어야 한다
    rules.append(f".face2 .tx:lang(en){{{_rule('.t:lang(en)')}}}")
    rules.append(f".face2 .tx[data-bold]:lang(en){{{_rule('.t.bold:lang(en)')}}}")
    rules.append(f".face2 button.bx:focus-visible{{{_rule('button.b:focus-visible')}}}")
    rules += [f'.face2 [data-fg="{name}"]{{color:var(--{name})}}' for name in draw.COLORS]

    # 상자의 모양. 표의 차례대로, 같은 무게의 선택자로 적어서 draw.paint처럼 뒤의 이름이 앞의 것을 덮는다.
    # 둥근 모서리와 바탕은 상자에, 테두리는 ::after에 둔다. 틀은 안쪽 여백을 상자의 끝에서부터 재고
    # 테두리를 그 위에 덧그리므로, 테두리가 자리를 차지하면 안 된다
    rules.append(".face2 [data-cls]{background:none}")
    rules.append('.face2 [data-cls]::after{content:"";position:absolute;inset:0;border:0 solid;border-radius:inherit;'
                 "pointer-events:none}")
    for name, (shape, bg, line) in draw.SHAPES.items():
        on = "[data-pointed]" if name == "point" else f'[data-cls~="{name}"]'
        parts = [part for part in shape.split(";") if part]
        box = [part for part in parts if part.startswith("border-radius")]
        edge = [part for part in parts if not part.startswith("border-radius")]
        if bg:
            box.append("background:none" if bg == "none" else f"background:var(--{bg})")
        if line:
            edge.append(f"border-color:var(--{line})")
        if box:
            rules.append(f".face2 {on}{{{';'.join(box)}}}")
        if edge:
            rules.append(f".face2 {on}::after{{{';'.join(edge)}}}")
    return "\n".join(rules) + "\n"


def source_files() -> list[Path]:
    """React 화면을 이루는 파일. face 바로 아래의 설정 파일과 src 아래의 모든 것. Python이 만드는 src/fixtures는 뺀다.

    설정 파일은 package.json, package-lock.json, tsconfig*.json, *.config.*(vite.config.ts, vitest.config.ts 등)이다.
    """
    found = []
    if FACE.is_dir():
        found = [path for path in FACE.iterdir() if path.is_file() and any(path.match(name) for name in CONFIGS)]
    src = FACE / "src"
    if src.is_dir():
        found += [path for path in src.rglob("*") if path.is_file() and "fixtures" not in path.relative_to(src).parts[:1]]
    return sorted(found, key=lambda path: path.relative_to(FACE).as_posix())


def sources() -> str:
    """React 소스의 지문(sha256). 빌드한 것이 지금의 소스로 만든 것인지 볼 때 쓴다."""
    digest = hashlib.sha256()
    for path in source_files():
        digest.update(path.relative_to(FACE).as_posix().encode("utf-8") + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def bundle() -> Bundle | None:
    """빌드한 React 화면(face/dist). 오류를 내지 않는다.

    없거나, 덜 만들어졌거나, view의 판이 다르거나, 도장을 찍은 뒤에 파일이 바뀌었으면 None.
    소스가 그 뒤에 바뀌었는지는 여기서 보지 않는다. 그것은 시험(도장의 src와 sources()를 견줌)이 본다.
    """
    try:
        js = (DIST / "face.js").read_bytes()
        style = (DIST / "face.css").read_bytes()
        stamp = json.loads((DIST / "stamp.json").read_text(encoding="utf-8"))
        if not isinstance(stamp, dict) or stamp.get("v") != VERSION:
            return None
        if (stamp.get("js"), stamp.get("css")) != (hashlib.sha256(js).hexdigest(), hashlib.sha256(style).hexdigest()):
            return None  # 도장이 가리키는 파일이 아니다
        return Bundle(js.decode("utf-8"), style.decode("utf-8"), stamp)
    except Exception:  # 얼굴 화면이 뜰 때 불리므로 어떤 까닭으로든 멈추면 안 된다. 없으면 BUILD 01로 그린다
        return None


def _squeeze(text: object) -> str:
    """빈칸과 줄바꿈을 모두 뺀 글. 줄이 어디서 나뉘든 같은 글이면 같게 나온다."""
    return "".join(str(text).split())


def _amount(amount) -> list | None:
    return list(amount) if amount else None


def _rule(selector: str) -> str:
    """draw.CSS에서 그 선택자의 규칙을 찾아 안에 적힌 것을 돌려준다."""
    found = re.search(r"(?:^|\})[ \t]*" + re.escape(selector) + r"\{([^}]*)\}", draw.CSS, re.MULTILINE)
    if not found:
        raise KeyError(f"draw.CSS에 {selector} 규칙이 없음")
    return found.group(1).replace("__FONT__", draw.FONT)


class _Walk:
    """나무 하나를 Item의 목록과 발을 맞춰 걷는다."""

    def __init__(self, items: list[Item], start: int, end: int):
        self.items, self.at, self.end = items, start, end

    def take(self, *kinds: str) -> Item:
        if self.at >= self.end:
            raise ViewDrift(f"나무에는 {'/'.join(kinds)}이(가) 더 있는데 Item이 모자람")
        item = self.items[self.at]
        self.at += 1
        if item.kind not in kinds:
            raise ViewDrift(f"나무는 {'/'.join(kinds)}인데 Item은 {item.kind}({item.text or item.icon or item.cls})")
        return item

    def node(self, node) -> dict:
        if isinstance(node, Text):
            return self.text(node)
        if isinstance(node, Icon):
            item = self.take("icon")
            if (item.icon, item.label, item.cls, item.w, item.h) != (node.name, node.label, node.cls, node.w, node.h):
                raise ViewDrift(f"그림이 나무와 다름: {item.icon}")
            return {"k": "icon", "name": node.name, "use": node.name if node.name in draw.ICONS else "cat-other",
                    "w": node.w, "h": node.h, "fg": item.fg, "label": node.label, "cls": node.cls, "owned": item.owner >= 0}
        if isinstance(node, Box):
            return self.box(node)
        if isinstance(node, Row):
            return {"k": "row", "gap": node.gap, "wrap": bool(node.wrap), "lineGap": node.line_gap,
                    "children": [self.node(child) for child in node.children]}
        if isinstance(node, Col):
            return {"k": "col", "gap": node.gap, "center": bool(node.center),
                    "children": [self.node(child) for child in node.children]}
        if isinstance(node, Cols):
            return {"k": "cols", "gap": node.gap, "children": [self.node(child) for child in node.children]}
        if isinstance(node, Split):
            return {"k": "split", "gap": node.gap, "middle": bool(node.middle), "stack": bool(node.stack),
                    "lineGap": node.line_gap, "left": self.node(node.left), "right": self.node(node.right)}
        if isinstance(node, Lead):
            return {"k": "lead", "gap": node.gap, "first": self.node(node.first), "rest": self.node(node.rest)}
        raise ViewDrift(f"모르는 조각: {type(node).__name__}")

    def text(self, node: Text) -> dict:
        """글 하나. 줄마다 Item이 하나씩이므로, 이어 붙인 것이 나무의 글과 같아질 때까지 가져온다."""
        want = _squeeze(node.text)
        lines = [self.take("text")]
        got = _squeeze(lines[0].text)
        while got != want:
            if not want.startswith(got):
                raise ViewDrift(f"글이 나무와 다름: {lines[-1].text}")
            lines.append(self.take("text"))
            got += _squeeze(lines[-1].text)
        first = lines[0]
        for line in lines:
            if (line.size, line.bold, line.align, line.where, line.lock, line.amount) != (
                    node.px, node.bold, node.align, node.where, node.lock, node.amount):
                raise ViewDrift(f"글의 줄이 나무와 다름: {line.text}")
            if (line.fg, line.h, line.owner) != (first.fg, first.h, first.owner):
                raise ViewDrift(f"한 글의 줄들이 서로 다름: {line.text}")
        return {"k": "text", "text": node.text, "px": node.px, "line": first.h, "bold": bool(node.bold), "fg": first.fg,
                "align": node.align, "nowrap": bool(node.nowrap), "where": node.where, "lock": node.lock,
                "amount": _amount(node.amount), "owned": first.owner >= 0}

    def box(self, node: Box) -> dict:
        item = self.take("box", "button")
        if (item.cls, item.act, item.key, item.label, item.lock) != (node.cls, node.act, node.key, node.label, node.lock) \
                or (item.kind == "button") != bool(node.act):
            raise ViewDrift(f"상자가 나무와 다름: {item.where or item.label or item.cls}")
        child = self.node(node.child)
        pointer = None
        if item.pointed:  # 가리키는 상자 뒤에는 화살표가 하나 놓인다. 여백에 둘지 테두리에 걸칠지는 틀이 정한 대로
            arrow = self.take("icon")
            if arrow.icon != "point":
                raise ViewDrift(f"가리키는 상자 뒤에 화살표가 없음: {item.where}")
            pointer = {"at": "gutter" if item.x == frame.MARGIN else "edge", "dx": arrow.x - item.x, "w": arrow.w, "h": arrow.h}
        pad_y, pad_x = node.pad
        return {"k": "box", "button": item.kind == "button", "cls": node.cls, "pad": [pad_y, pad_x],
                "stretch": bool(node.stretch), "center": bool(node.center), "top": bool(node.top),
                "minW": node.min_w, "minH": node.min_h, "act": node.act, "key": node.key, "label": node.label,
                "where": item.where, "lock": node.lock, "pointed": item.pointed, "pointer": pointer, "child": child}
