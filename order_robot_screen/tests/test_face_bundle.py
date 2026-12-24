"""빌드한 React 화면(face/dist)과 그 소스(face/src). 묶음이 지금의 소스와 지금의 화면으로 만든 것인지, 소스가 약속을 지키는지.

여기 시험은 건너뛰지 않는다. 묶음이 없거나 낡았으면 떨어지고, 무엇을 돌리면 되는지 알려 준다.
"""

import json
import re
from pathlib import Path

import show_face
from core import draw, view

BUILD = "face 폴더에서 npm run build를 돌림(처음이면 npm install 먼저)"

# 묶음이 다른 파일을 끌어오는 글. Streamlit은 face.js 하나만 브라우저에 싣는다
DEFAULT = re.compile(r"\bexport\s+default\b|\bexport\s*\{[^{}]*\bas\s+default\b[^{}]*\}")
PULLS = {
    "import 문": re.compile(r"""(?:^|[;{}])\s*import\s*(?:["']|[\w$*{][^;()='"]*?\bfrom\s*["'])""", re.M),
    "import()": re.compile(r"\bimport\s*\("),
    "다른 파일의 것을 다시 내보내는 export": re.compile(r"""(?:^|[;{}])\s*export\s*(?:\*|\{[^{}]*\})[^;()='"]*?\bfrom\s*["']""", re.M),
}

# CSS에 색을 적는 글
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
PAINT = re.compile(r"\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix|light-dark)\(", re.I)
NAMED = {"black", "white", "red", "green", "blue", "yellow", "orange", "purple", "pink", "brown", "gray", "grey", "silver",
         "gold", "navy", "teal", "aqua", "cyan", "magenta", "lime", "olive", "maroon", "fuchsia"}  # 흔한 색 이름. 전부는 아니다

# 금액을 만지거나 적는 글. 수를 글로 바꾸는 것, 글을 수로 읽는 것, 금액의 단위
MONEY = re.compile(r"toLocaleString|Intl\.|toFixed|parseInt|parseFloat|원|₩")
AMOUNT = ("facts.ts", "layout/Text.tsx", "types.ts")  # amount라는 말이 나와도 되는 파일. 받은 것을 표시로 달고, 그 표시를 읽는다


def short(path: Path) -> str:
    return path.relative_to(view.FACE.parent).as_posix()


def built(name: str) -> bytes:
    """빌드한 파일. 없으면 무엇을 돌리면 되는지 알리며 떨어진다."""
    path = view.DIST / name
    assert path.is_file(), f"빌드한 파일이 없음({short(path)}). {BUILD}"
    return path.read_bytes()


def stamp() -> dict:
    """묶음에 찍힌 도장. JS 시험을 모두 통과한 묶음에만 찍힌다."""
    path = view.DIST / "stamp.json"
    assert path.is_file(), f"도장이 없음({short(path)}). 도장은 JS 시험을 통과한 묶음에만 찍힌다. {BUILD}"
    try:
        mark = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        mark = None
    assert isinstance(mark, dict), f"도장을 읽을 수 없음({short(path)}). {BUILD}"
    return mark


def sources() -> dict[str, str]:
    """시험 파일이 아닌 React 소스. src에서부터의 길과 그 글. Python이 만드는 fixtures는 들어 있지 않다."""
    src = view.FACE / "src"
    found = {path.relative_to(src).as_posix(): path.read_bytes().decode("utf-8", errors="replace")
             for path in view.source_files() if src in path.parents and not path.name.endswith(show_face.TEST_FILES)}
    assert found, f"React 소스가 없음({short(src)})"
    return found


def lines(texts: dict[str, str], pattern: re.Pattern) -> list[str]:
    """pattern이 나오는 줄을 모두. '파일:줄 글'로 적는다."""
    return [f"{name}:{number} {line.strip()[:80]}" for name, text in sorted(texts.items())
            for number, line in enumerate(text.splitlines(), 1) if pattern.search(line)]


def declarations(css: str) -> list[str]:
    """CSS의 { } 안에 적힌 '속성:값'들. 설명과 선택자는 뺀다. #face 같은 선택자를 색으로 잘못 읽지 않으려는 것이다."""
    parts = re.split(r"([{};])", re.sub(r"/\*.*?\*/", "", css, flags=re.S))
    found, depth = [], 0
    for text, mark in zip(parts[0::2], parts[1::2] + [""]):
        if mark == "{":  # 바로 앞의 글은 선택자다
            depth += 1
            continue
        if depth and text.strip():
            found.append(text.strip())
        if mark == "}":
            depth -= 1
    return found


def colours(css: str) -> list[str]:
    """CSS에서 색을 적은 '속성:값'들. 없으면 빈 목록."""
    mine = "|".join(re.escape(name) for name in draw.COLORS)
    variable = re.compile(rf"var\(\s*--(?:{mine})\s*[,)]")  # --bar는 색이고 --bar-h는 높이다. 이름이 끝까지 같아야 한다
    found = []
    for line in declarations(css):
        name, _, value = line.partition(":")
        words = {word.lower() for word in re.findall(r"[A-Za-z]+(?:-[A-Za-z]+)*", value)}
        if (HEX.search(value) or PAINT.search(value) or variable.search(value) or words & NAMED
                or (name.startswith("--") and name[2:].strip() in draw.COLORS)):
            found.append(line)
    return found


def test_the_bundle_was_built_from_these_sources():
    """묶음은 지금의 소스로 만든 것이고, 도장을 찍은 뒤로 바뀌지 않았다. 그래서 얼굴 화면이 이 묶음을 쓸 수 있다."""
    js, style, mark = built("face.js"), built("face.css"), stamp()
    assert mark.get("v") == view.VERSION, f"도장에 적힌 view의 판({mark.get('v')!r})이 지금의 판({view.VERSION})과 다름. {BUILD}"
    assert mark.get("js") == show_face.sha256(js), f"face.js가 도장을 찍은 뒤에 바뀜. {BUILD}"
    assert mark.get("css") == show_face.sha256(style), f"face.css가 도장을 찍은 뒤에 바뀜. {BUILD}"
    assert mark.get("src") == view.sources(), f"묶은 뒤에 React 소스나 설정 파일(face/src, face/package.json 등)이 바뀜. {BUILD}"
    assert view.bundle() == view.Bundle(js.decode("utf-8"), style.decode("utf-8"), mark)  # 얼굴 화면이 읽는 것도 이것이다

    # 도장의 판은 Python이 적는다. React가 아는 판은 소스에 따로 적혀 있으므로 따로 본다. 다르면 React는 모든 화면을 그리지 않는다
    types = view.FACE / "src" / "types.ts"
    told = re.search(r"\bVERSION\b[^=\n]*=\s*(\d+)", types.read_text(encoding="utf-8")) if types.is_file() else None
    assert told and int(told[1]) == view.VERSION, (
        f"{short(types)}의 VERSION이 core/view.py의 VERSION({view.VERSION})과 다름. 둘을 같게 고치고 {BUILD}")


def test_the_js_tests_ran_on_todays_views():
    """JS 시험이 그려 본 화면이 지금 Python이 만드는 화면이다. 틀이나 view를 고치고 다시 빌드하지 않았으면 여기서 떨어진다."""
    mark = stamp()
    now = show_face.fixtures_text().encode("utf-8")  # 파일을 읽지 않고 지금 다시 만든다
    assert mark.get("fixtures") == show_face.sha256(now), (
        f"JS 시험이 본 화면(fixtures)이 지금 Python이 만드는 화면과 다름. 화면이나 view를 고친 뒤에 다시 빌드하지 않았음. {BUILD}")
    assert show_face.FIXTURES.is_file() and show_face.FIXTURES.read_bytes() == now, (
        f"fixtures 파일이 지금 Python이 만드는 것과 다름({short(show_face.FIXTURES)}). {BUILD}")
    tests = mark.get("tests")
    assert type(tests) is int and tests > 0, f"도장에 통과한 JS 시험의 수가 없음({tests!r}). {BUILD}"


def test_the_bundle_is_one_module():
    """face.js는 혼자서 도는 모듈 하나다. 함수 하나를 기본으로 내보내고, 다른 파일을 끌어오지 않는다."""
    # 그물이 성기지 않은지 먼저 본다
    pulling = ('import React from "react";', 'var a=1;import{useState as b}from"react";', "import * as c from './c.js'",
               'import"./face.css";', 'const d = await import("./d.js")', 'export { e } from "./e.js"', "export*from'./f.js'")
    assert all(any(pattern.search(text) for pattern in PULLS.values()) for text in pulling)
    plain = 'r.setProperty("display", "none", "important"); var important = 1; export { nt as default };'
    assert not any(pattern.search(plain) for pattern in PULLS.values()) and DEFAULT.search(plain)
    assert DEFAULT.search("export default function face() {}") and not DEFAULT.search("export { face };")

    js = built("face.js").decode("utf-8")
    assert DEFAULT.search(js), f"face.js가 기본으로 내보내는 것이 없음(export default). Streamlit은 그 함수를 부른다. {BUILD}"
    for name, pattern in PULLS.items():
        found = pattern.search(js)
        assert not found, (f"face.js에 {name}이 있음: {js[found.start():found.start() + 80]!r}. "
                           "Streamlit은 face.js 하나만 싣는다. React까지 모두 한 파일에 묶는다(face/vite.config.ts)")
    assert "process.env" not in js, "face.js에 process.env가 남아 있음. 브라우저에는 process가 없다. face/vite.config.ts의 define을 봄"
    assert "</script" not in js.lower(), "face.js에 </script가 들어 있음. 페이지에 끼워 넣을 때 코드가 거기서 끊긴다"
    assert "@import" not in built("face.css").decode("utf-8"), "face.css가 다른 CSS를 끌어옴(@import). CSS도 한 파일에 묶는다"
    name = show_face.fixture_pages()[0].name  # 시험이 그려 보는 화면은 묶음에 들어가면 안 된다. 수 메가바이트를 창마다 싣게 된다
    assert name not in js, f"face.js에 시험용 화면(src/fixtures)이 들어 있음({name!r}). fixtures는 시험 파일에서만 읽는다"


def test_the_layout_css_has_no_colours():
    """자리를 잡는 CSS(face.css)에는 색이 없다. 색과 모양은 view.css()가 core/draw.py의 표로 만든다. 묶은 CSS도 마찬가지다."""
    # 그물이 성기지 않은지 먼저 본다
    coloured = (".a{color:#fff}", ".a{border:1px solid RED}", ".a{background:var(--paper)}", ".a{fill:rgb(0 0 0)}",
                ".a{box-shadow:0 0 4px hsla(0,0%,0%,.2)}", ".a{--ink:inherit}", "@media print{.a{stroke:var( --bar )}}",
                ".a{outline:2px solid color-mix(in srgb,currentColor 50%,transparent)}")
    assert all(colours(css) for css in coloured)
    plain = "/* #fff red */#face .a:hover{height:var(--bar-h);color:inherit;stroke:currentColor;background:0 0;fill:none}"
    assert colours(plain) == [] and len(declarations(plain)) == 5

    sheets = {f"face/src/{name}": text for name, text in sources().items() if name.endswith(".css")}
    assert "face/src/face.css" in sheets, "자리를 잡는 CSS가 없음(face/src/face.css)"
    sheets["face/dist/face.css"] = built("face.css").decode("utf-8")
    for name, css in sheets.items():
        assert declarations(css), f"{name}에 규칙이 없음"
        bad = colours(css)
        assert not bad, f"{name}에 색이 적혀 있음({len(bad)}곳): {bad[:8]}. 색은 core/draw.py의 표에만 적는다. CSS로는 view.css()가 만든다"


def test_no_money_arithmetic_in_the_sources():
    """금액은 Python만 셈하고 적는다. React는 view가 준 글을 글자 그대로 옮긴다.

    그래서 React 소스에는 수를 글로 바꾸거나 글을 수로 읽는 함수도, 금액의 단위도 없다. 설명에도 적지 않는다.
    amount라는 말은 정해진 세 파일에만 나온다. 그 밖의 파일은 금액이 있는지도 모른다.
    """
    sample = {"a.ts": "const a = n.toLocaleString()\nconst b = new Intl.NumberFormat()\nc.toFixed(0)\nparseInt(d)\n"
                      "parseFloat(e)\nconst f = `${g}원`\nconst h = '₩' + i\nconst j = String(k)\n"}
    assert len(lines(sample, MONEY)) == 7  # 그물이 성기지 않은지 먼저 본다

    texts = sources()
    bad = lines(texts, MONEY)
    assert not bad, f"React 소스가 금액을 만지거나 적음({len(bad)}곳): {bad[:8]}. 금액의 글은 Python이 만든 것을 그대로 옮긴다"
    bad = lines({name: text for name, text in texts.items() if name not in AMOUNT}, re.compile("amount", re.I))
    assert not bad, f"amount를 정해진 파일({', '.join(AMOUNT)}) 밖에서 씀({len(bad)}곳): {bad[:8]}"
