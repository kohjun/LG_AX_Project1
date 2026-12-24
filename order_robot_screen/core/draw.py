"""자리가 정해진 화면을 HTML로 그린다. 계산은 하지 않고 정해진 자리에 놓기만 한다.

화면은 기준표에 적힌 크기(1920x1080)의 판 하나다. 창이 그보다 작으면 통째로 줄여서 보여 준다.
"""

from __future__ import annotations

from html import escape

from core.layout import Item

# 색. 검사기가 글과 바탕의 대비를 잴 때도 이 표를 읽는다
COLORS = {
    "paper": "#FFFFFF",  # 메뉴가 놓이는 바탕
    "ink": "#12203A",  # 글과 테두리. 쪽빛
    "face": "#12203A",  # 로봇의 얼굴과 건네는 말의 바탕
    "bar": "#E8EDF4",  # 잠긴 줄의 바탕
    "point": "#FFD23F",  # 가리키는 곳
    "price": "#A51C16",  # 가격
    "onface": "#FFFFFF",  # 얼굴 위의 글
    "onfill": "#FFFFFF",  # 짙게 칠한 버튼 위의 글
}

# 상자의 모양. 이름: (CSS의 모양, 바탕색, 선의 색). 한 상자에 여러 이름이 붙으면 표에서 뒤에 적힌 것이 앞의 것을 덮는다.
# 색은 COLORS의 이름이고, 바탕색 "none"은 바탕을 지운다는 뜻이다.
# CSS도 이 표로 만들고 검사기도 이 표를 읽으므로, 그려지는 색과 검사하는 색이 어긋나지 않는다
SHAPES = {
    "strip": ("", "face", ""),  # 건네는 말
    "bar": ("border-top:3px solid", "bar", "ink"),  # 잠긴 줄
    "row": ("border:3px solid;border-radius:22px", "paper", "ink"),  # 메뉴 한 줄
    "sold": ("border-style:dashed", "", ""),  # 품절
    "btn": ("border:4px solid;border-radius:22px", "paper", "ink"),
    "primary": ("", "ink", ""),  # 그 화면에서 가장 중요한 버튼
    "on": ("", "ink", ""),  # 고른 것
    "tag": ("border-radius:14px", "ink", ""),
    "line": ("border-bottom:3px solid", "", "ink"),  # 영수증의 한 줄
    "panel": ("border-radius:22px", "bar", ""),
    "notice": ("border-left:14px solid", "bar", "ink"),
    "bare": ("", "none", "onface"),  # 얼굴 위에 놓는 안내
    "point": ("border:8px solid", "point", "ink"),  # 가리키는 곳
}


def paint(cls: str, pointed: bool = False) -> tuple[str, str]:
    """그 모양의 상자에 실제로 칠하는 (바탕색, 선의 색). 칠하지 않으면 빈 글자."""
    names = cls.split() + (["point"] if pointed else [])
    bg = line = ""
    for name, (_, shape_bg, shape_line) in SHAPES.items():
        if name in names:
            if shape_bg:
                bg = "" if shape_bg == "none" else shape_bg
            line = shape_line or line
    return bg, line


def stage_bg(kind: str) -> str:
    """아무 상자도 없는 곳의 바탕색."""
    return "face" if kind == "face" else "paper"


def _shape_css() -> str:
    rules = []
    for name, (shape, bg, line) in SHAPES.items():
        parts = [shape] if shape else []
        if bg:
            parts.append("background:none" if bg == "none" else f"background:var(--{bg})")
        if line:
            parts.append(f"border-color:var(--{line})")
        rules.append(f".b.{name}{{{';'.join(parts)}}}")
    rules += [f".t.{name},.i.{name}{{color:var(--{name})}}" for name in COLORS]
    return "\n".join(rules)


# 글의 폭은 textsize.py의 표로 계산한다. 그 표와 실제가 같도록 두 가지를 맞춰 둔다.
# 하나, 글자 사이를 좁히는 조정과 이음자를 끈다. 둘, 이 글꼴은 영어 문서에서 띄어쓰기가
# 0.224em(굵은 글씨 0.227em)으로 좁아지므로 한국어 문서와 같은 0.28em이 되게 넓힌다(크롬에서 잰 값)
FONT = '"Noto Sans KR", "Malgun Gothic", sans-serif'

_BOWL = '<path d="M12 50h76c0 21-15 34-38 34S12 71 12 50z"/>'
ICONS = {
    # 이름: (그림판 크기, 그림). 선은 currentColor로 그린다
    "pepper": ("0 0 42 80", '<path d="M12 24c8-5 20-3 23 6 5 16-8 38-29 46 9-13 9-26 5-40-1-5-2-9 1-12z" '
                            'fill="currentColor" stroke="none"/><path d="M22 21c0-8 4-13 11-16" stroke-width="6"/>'),
    "check": ("0 0 60 60", '<path d="M8 32l16 16 28-34" stroke-width="10"/>'),
    "up": ("0 0 56 36", '<path d="M6 30L28 8l22 22" stroke-width="10"/>'),
    "down": ("0 0 56 36", '<path d="M6 6l22 22L50 6" stroke-width="10"/>'),
    # 가리키는 화살표. 버튼의 테두리에 걸쳐 놓일 때 테두리 색에 묻히지 않게 흰 테를 두른다
    "point": ("0 0 34 48", '<path d="M3 3l28 21L3 45z" fill="currentColor" stroke="var(--paper)" stroke-width="8" '
                           'paint-order="stroke"/>'),
    "eyes-idle": ("0 0 760 360", '<g fill="currentColor" stroke="none"><rect x="150" y="30" width="170" height="300" rx="85"/>'
                                 '<rect x="440" y="30" width="170" height="300" rx="85"/></g>'),
    "eyes-moving": ("0 0 760 360", '<g fill="currentColor" stroke="none"><rect x="190" y="90" width="190" height="180" rx="90"/>'
                                   '<rect x="480" y="90" width="190" height="180" rx="90"/></g>'),
    "eyes-happy": ("0 0 760 360", '<g stroke-width="58"><path d="M140 250q95-190 190 0"/><path d="M430 250q95-190 190 0"/></g>'),
    "cat-stew": ("0 0 100 100", _BOWL + '<path d="M38 36c-5-7 5-11 0-19M60 36c-5-7 5-11 0-19"/>'),
    "cat-rice": ("0 0 100 100", _BOWL + '<path d="M22 50c2-22 54-22 56 0"/>'),
    "cat-noodle": ("0 0 100 100", _BOWL + '<path d="M56 12L42 50M72 14L56 50"/>'),
    "cat-grill": ("0 0 100 100", '<path d="M8 54h62v6c0 10-8 18-18 18H26C16 78 8 70 8 60zM70 58h24M26 40V28M40 40V22M54 40V28"/>'),
    "cat-side": ("0 0 100 100", '<circle cx="36" cy="60" r="26"/><circle cx="36" cy="60" r="11"/><circle cx="76" cy="34" r="16"/>'),
    "cat-drink": ("0 0 100 100", '<path d="M28 28h44l-6 58H34zM52 28l8-20"/>'),
    "cat-other": ("0 0 100 100", '<circle cx="50" cy="52" r="36"/><circle cx="50" cy="52" r="17"/>'),
}

CSS = """
*{box-sizing:border-box;margin:0}
html,body{height:100%}
body{background:var(--face);overflow:hidden}
#fit{position:fixed;inset:0;overflow:hidden}
#stage{position:absolute;left:0;top:0;transform-origin:0 0;overflow:hidden;background:var(--paper);color:var(--ink);font-family:__FONT__}
#stage.face{background:var(--face)}
.b,.t,.i{position:absolute}
.t{white-space:nowrap;pointer-events:none;font-weight:400;font-kerning:none;font-variant-ligatures:none}
.t.bold{font-weight:700}
.t:lang(en){word-spacing:.056em}.t.bold:lang(en){word-spacing:.053em}
.i{pointer-events:none;overflow:visible;fill:none;stroke:currentColor;stroke-width:7;stroke-linecap:round;stroke-linejoin:round}
.b{background:none;border:0 solid}
button.b{font:inherit;color:inherit;padding:0;cursor:pointer;-webkit-tap-highlight-color:transparent}
button.b:focus-visible{outline:6px solid var(--ink);outline-offset:6px}
button.b:active{filter:brightness(.92)}
__SHAPES__
@media (prefers-reduced-motion:no-preference){
  #stage.face .eyes rect{transform-box:fill-box;transform-origin:center;animation:blink 6s infinite}
  @keyframes blink{0%,46%,50%,100%{transform:scaleY(1)}48%{transform:scaleY(.08)}}
}
"""

FIT = (
    "(function(){var s=document.getElementById('stage');function f(){var k=Math.min(innerWidth/%(w)d,innerHeight/%(h)d);"
    "s.style.transform='scale('+k+')';s.style.left=(innerWidth-%(w)d*k)/2+'px';s.style.top=(innerHeight-%(h)d*k)/2+'px'}"
    "addEventListener('resize',f);f()})();"
)


def html(screen, title: str | None = None) -> str:
    """화면 하나를 혼자 열 수 있는 HTML 문서로."""
    variables = ";".join(f"--{name}:{value}" for name, value in COLORS.items())
    body = "\n".join(_element(item) for item in screen.items if item.kind != "box" or item.cls)
    title = title or f"{screen.kind} {screen.page + 1}/{screen.pages}"
    return (
        f'<!doctype html>\n<html lang="{screen.lang}">\n<head>\n<meta charset="utf-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{escape(title)}</title>\n'
        f"<style>:root{{{variables}}}{CSS.replace('__FONT__', FONT).replace('__SHAPES__', _shape_css())}</style>\n"
        f'</head>\n<body>\n<div id="fit">'
        f'<main id="stage" class="{screen.kind}" data-page="{screen.page}" data-pages="{screen.pages}" '
        f'style="width:{screen.width}px;height:{screen.height}px">\n{body}\n</main></div>\n'
        f"<script>{FIT % {'w': screen.width, 'h': screen.height}}</script>\n</body>\n</html>\n"
    )


def piece(screen) -> dict:
    """다른 화면(Streamlit) 안에 끼워 넣을 조각. html()과 같은 것을 그리되, 문서가 아니라 무대와 꾸밈으로 나눠 준다.

    끼우는 쪽은 .wrap 안에 무대를 넣고, .wrap의 폭에 맞춰 무대를 줄이거나 늘린다.
    """
    body = "\n".join(_element(item) for item in screen.items if item.kind != "box" or item.cls)
    stage = (
        f'<main id="stage" class="{screen.kind}" lang="{screen.lang}" data-page="{screen.page}" data-pages="{screen.pages}" '
        f'style="width:{screen.width}px;height:{screen.height}px">\n{body}\n</main>'
    )
    return {"stage": stage, "width": screen.width, "height": screen.height}


def piece_css() -> str:
    """piece()의 무대를 꾸미는 CSS. 화면이 바뀌어도 같다."""
    variables = ";".join(f"--{name}:{value}" for name, value in COLORS.items())
    return (
        f".wrap{{{variables};position:relative;width:100%;overflow:hidden;background:var(--face);border-radius:18px}}"
        + CSS.replace("__FONT__", FONT).replace("__SHAPES__", _shape_css())
    )


def _element(item: Item) -> str:
    place = f"left:{item.x}px;top:{item.y}px;width:{item.w}px;height:{item.h}px"
    if item.kind == "text":
        hidden = ' aria-hidden="true"' if item.owner >= 0 else ""
        return (
            f'<div class="t {item.fg}{" bold" if item.bold else ""}"{hidden} '
            f'style="{place};font-size:{item.size}px;line-height:{item.h}px;text-align:{item.align}">{escape(item.text)}</div>'
        )
    if item.kind == "icon":
        box, shape = ICONS.get(item.icon) or ICONS["cat-other"]
        name = f' role="img" aria-label="{escape(item.label)}"' if item.label and item.owner < 0 else ' aria-hidden="true"'
        return f'<svg class="i {item.fg} {item.cls}"{name} style="{place}" viewBox="{box}">{shape}</svg>'
    cls = f"b {item.cls}{' point' if item.pointed else ''}"
    if item.kind == "button":
        return (
            f'<button type="button" class="{cls}" data-act="{escape(item.act)}" data-key="{escape(item.key)}" '
            f'aria-label="{escape(item.label)}" style="{place}"></button>'
        )
    return f'<div class="{cls}" style="{place}"></div>'
