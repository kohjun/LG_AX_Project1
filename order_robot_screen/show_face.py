"""React로 그리는 얼굴 화면(face 폴더)을 만들 때 쓰는 것. AI도 데이터베이스도 쓰지 않는다.

    uv run python show_face.py fixtures   # JS 시험이 그려 볼 화면을 face/src/fixtures/views.json에 쓴다
    uv run python show_face.py stamp      # 빌드한 것(face/dist)에 도장을 찍는다
    uv run python show_face.py gallery    # BUILD 01과 React의 그림을 나란히 보는 out/face/index.html을 쓴다
    uv run python show_face.py accept     # 그 파일을 창 없는 브라우저로 열어 React가 제대로 그리는지 본다

fixtures는 얼려 둔 BUILD 01의 화면(tests/frozen.py)에서 골라, 브라우저에 보내는 것 그대로를 적는다.
같은 코드와 같은 메뉴판이면 언제나 같은 파일이 나온다.

stamp는 빌드한 것이 어느 소스와 어느 fixtures로 시험을 거쳤는지 face/dist/stamp.json에 적는다.
아래 가운데 하나라도 해당하면 찍지 않고 1을 돌려준다.

    JS 시험을 돌리지 않았거나, 떨어졌거나, 건너뛴 시험이 있거나, 시험 파일 가운데 돌지 않은 것이 있다
    시험을 돌린 뒤에 소스나 fixtures가 바뀌었다
    fixtures가 지금 Python이 만드는 것과 다르다
    묶은 뒤에 소스가 바뀌었다

도장이 없거나 맞지 않으면 얼굴 화면은 React를 쓰지 않고 BUILD 01로 그린다.

face 폴더에서 npm run build를 하면 fixtures, 형식 검사, JS 시험, 묶기, stamp가 이 차례로 돈다.

gallery는 화면과 묶음(face/dist/face.js)을 HTML 파일 하나에 넣는다. 서버 없이 파일을 열면 된다.
쪽마다 왼쪽에 BUILD 01의 그림, 오른쪽에 React의 그림이 나오고, React가 그리지 못한 쪽은 그 까닭이 적힌다.
넣는 화면은 show.py가 따라가는 주문의 화면과 JS 시험이 그려 보는 화면(tests/frozen.py에서 고른 것)이다.

accept는 gallery를 새로 쓰고, 크롬이나 엣지를 창 없이 띄워 모든 쪽을 그려 보게 한 뒤 결과를 읽는다.
아래가 모두 맞아야 0을 돌려준다.

    글꼴의 폭이 Python의 계산과 같다
    그린 것이 Python이 보낸 것과 다르거나(content), 판이 다르거나(version), 그리다 멈춘(error) 쪽이 없다
    글, 그림, 상자의 색이 core/draw.py의 표와 같다

자리가 넘쳐서(over) BUILD 01로 바꿔 그린 쪽은 떨어뜨리지 않고 이름을 적는다. 순서 2에서 볼 것들이다.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from core import draw, view
from core.frame import Screen
from core.spec import PARTS
from tests import frozen

FIXTURES = view.FACE / "src" / "fixtures" / "views.json"
REPORT = view.FACE / "node_modules" / ".face" / "tests.json"  # vitest가 쓰는 시험 보고서
STAMP = view.DIST / "stamp.json"
TEST_FILES = (".test.ts", ".test.tsx")  # JS 시험 파일의 이름 끝. face/vitest.config.ts의 include와 같아야 한다


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pointed_kind(screen: Screen) -> tuple[str, str] | None:
    """이 쪽이 가리키는 것의 종류와 화살표의 자리. 가리킨 것이 화면에 없으면 None."""
    item = next((item for item in screen.items if item.pointed), None)
    if item is None:
        return None
    kind = item.where.split()[0] if item.act.startswith("open:") else item.act.split(":")[0]  # 메뉴는 부품의 이름으로 가른다
    box = next(node for node in _boxes(view.of(screen)) if node["pointed"])
    return kind, box["pointer"]["at"]


@lru_cache(maxsize=1)
def fixture_pages() -> tuple[frozen.Page, ...]:
    """JS 시험이 그려 볼 쪽. 얼려 둔 차례 그대로 고른다.

    golden과 corner는 모두, pointed는 가리키는 것의 종류와 화살표의 자리마다 첫 쪽 하나씩,
    random은 부품이 설계서의 차례와 다르게 놓인 쪽만.
    """
    picked = frozen.pages("golden") + frozen.pages("corner")
    seen = set()
    for page in frozen.pages("pointed"):
        kind = pointed_kind(page.screen)
        if kind is not None and kind not in seen:
            seen.add(kind)
            picked.append(page)
    for page in frozen.pages("random"):
        order = [int(role[5:]) for role, *_ in page.screen.roots if role.startswith("part:")]
        if order != sorted(order):
            picked.append(page)
    return tuple(picked)


def fixtures_text() -> str:
    """views.json에 적을 글. 파일에는 이 글을 UTF-8로 그대로 쓴다."""
    out = {
        "v": view.VERSION,
        "fields": view.FIELDS,
        "parts": list(PARTS),
        "icons": view.icons(),
        "pages": [{"name": page.name, "data": view.data(page.screen)} for page in fixture_pages()],
    }
    return json.dumps(out, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fixtures() -> int:
    data = fixtures_text().encode("utf-8")
    pages = len(fixture_pages())
    if FIXTURES.is_file() and FIXTURES.read_bytes() == data:  # 그대로면 건드리지 않는다. 파일의 시각이 바뀌면 JS 시험을 다시 돌려야 한다
        print(f"{FIXTURES}: {pages}쪽, {len(data):,}바이트. 그대로라서 다시 쓰지 않음")
        return 0
    FIXTURES.parent.mkdir(parents=True, exist_ok=True)
    FIXTURES.write_bytes(data)
    print(f"{FIXTURES}: {pages}쪽, {len(data):,}바이트를 씀")
    return 0


def stamp_problems() -> list[str]:
    """도장을 찍을 수 없는 까닭. 빈 목록이면 찍어도 된다."""
    found = []
    built = [view.DIST / "face.js", view.DIST / "face.css"]
    for path in built:
        if not path.is_file():
            found.append(f"빌드한 파일이 없음({_short(path)}). face 폴더에서 npm run bundle을 먼저 돌림")
    if not FIXTURES.is_file():
        found.append(f"fixtures가 없음({_short(FIXTURES)}). uv run python show_face.py fixtures를 먼저 돌림")
    elif FIXTURES.read_bytes() != fixtures_text().encode("utf-8"):  # 시험이 본 화면이 지금의 화면이어야 한다
        found.append(f"fixtures가 지금 Python이 만드는 것과 다름({_short(FIXTURES)}). "
                     "uv run python show_face.py fixtures와 npm run test를 다시 돌림")
    if not REPORT.is_file():
        return found + [f"JS 시험 보고서가 없음({_short(REPORT)}). face 폴더에서 npm run test를 먼저 돌림"]
    try:
        report = json.loads(REPORT.read_text(encoding="utf-8"))
        passed, failed = int(report["numPassedTests"]), int(report["numFailedTests"]) + int(report["numFailedTestSuites"])
        skipped = int(report["numPendingTests"]) + int(report["numTodoTests"])
        success = report["success"] is True
        ran = {_same(view.FACE / result["name"]): Path(result["name"]).name for result in report["testResults"]}  # 돌린 시험 파일
    except (OSError, ValueError, KeyError, TypeError):
        return found + [f"JS 시험 보고서를 읽을 수 없음({_short(REPORT)})"]
    if failed or not success:
        found.append(f"JS 시험이 떨어짐(통과 {passed}개, 탈락 {failed}개)")
    elif passed < 1:
        found.append("JS 시험이 하나도 돌지 않음")
    if skipped:
        found.append(f"건너뛴 JS 시험이 {skipped}개 있음. 건너뛰지 않고 모두 돌림")

    # 지금 있는 시험 파일이 모두 돌았어야 한다. 몇 개만 골라 돌린 보고서로는 찍지 않는다
    sources = view.source_files()
    tests = {_same(path): _short(path) for path in sources if path.name.endswith(TEST_FILES)}
    missed = [name for path, name in tests.items() if path not in ran]
    gone = sorted(name for path, name in ran.items() if path not in tests)
    if missed:
        found.append(f"돌지 않은 시험 파일이 {len(missed)}개 있음({', '.join(missed[:3])}). npm run test로 모두 돌림")
    if gone:
        found.append(f"보고서에 있는 시험 파일이 지금은 없음({', '.join(gone[:3])}). npm run test를 다시 돌림")

    tested = REPORT.stat().st_mtime_ns
    later = [path for path in sources + [FIXTURES] if path.is_file() and path.stat().st_mtime_ns > tested]
    if later:
        found.append(f"JS 시험을 돌린 뒤에 바뀐 파일이 {len(later)}개 있음({', '.join(_short(path) for path in later[:3])}). "
                     "npm run test를 다시 돌림")
    for path in built:  # 묶은 뒤에 소스를 고쳤으면 그 묶음은 지금의 소스로 만든 것이 아니다
        if path.is_file():
            later = [source for source in sources if source.stat().st_mtime_ns > path.stat().st_mtime_ns]
            if later:
                found.append(f"{path.name}을(를) 묶은 뒤에 바뀐 소스가 {len(later)}개 있음"
                             f"({', '.join(_short(source) for source in later[:3])}). npm run bundle을 다시 돌림")
    return found


def stamp() -> int:
    found = stamp_problems()
    if found:
        print("도장을 찍지 않음.")
        for why in found:
            print(f"  {why}")
        return 1
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    mark = {
        "v": view.VERSION,
        "src": view.sources(),
        "fixtures": sha256(FIXTURES.read_bytes()),
        "js": sha256((view.DIST / "face.js").read_bytes()),
        "css": sha256((view.DIST / "face.css").read_bytes()),
        "tests": int(report["numPassedTests"]),
    }
    STAMP.write_text(json.dumps(mark, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{STAMP}: 도장을 찍음. JS 시험 {mark['tests']}개 통과")
    return 0


def _boxes(v: dict):
    """view에 든 상자를 그리는 차례대로."""

    def walk(node: dict | None):
        if node is None:
            return
        if node["k"] == "box":
            yield node
        for key in ("child", "left", "right", "first", "rest"):
            if key in node:
                yield from walk(node[key])
        for child in node.get("children", ()):
            yield from walk(child)

    yield from walk(v["say"])
    for run in v["area"]:
        for block in run["blocks"]:
            yield from walk(block)
    for name in ("prev", "next"):
        yield from walk((v["pager"] or {}).get(name))
    yield from walk(v["bar"]["buttons"])
    yield from walk(v["bar"]["total"])


def _short(path: Path) -> str:
    """face 폴더에서부터 적은 길."""
    return path.relative_to(view.FACE.parent).as_posix()


def _same(path: Path) -> str:
    """같은 파일이면 같게 나오는 길. 보고서는 길을 /로 적고, 윈도우에서는 대소문자가 다를 수 있다."""
    return os.path.normcase(os.path.realpath(path))


OUT = Path(__file__).resolve().parent / "out" / "face"
GALLERY = OUT / "index.html"  # 모아 보기
ACCEPTED = OUT / "report.json"  # 브라우저 검사가 마지막으로 받은 보고서
BUDGET = 120_000  # 밀리초. 창 없는 브라우저에게 주는 시간(브라우저 안의 시계로 잰다)
PATIENCE = 300  # 초. 브라우저가 이만큼 지나도 끝나지 않으면 그만둔다

# 모아 보기의 묶음: 무엇을 모은 것인가
GROUPS = {
    "show": "주문을 따라간 화면(show.py)",
    "golden": "기본 화면과 손으로 적은 설계서",
    "corner": "드문 경우",
    "pointed": "가리킨 화면",
    "random": "아무렇게나 지은 설계서",
}
# 브라우저가 알려 오는 까닭(짧은 말)을 사람이 읽을 말로
REASONS = {
    "version": "React 묶음과 Python이 쓰는 view의 판이 다름",
    "content": "그린 것이 Python이 보낸 것과 다름",
    "font": "글꼴의 폭이 계산과 다름",
    "error": "React가 그리다가 멈춤",
    "over:say": "건네는 말이 제자리를 넘침",
    "over:area": "부품이 제자리를 넘침",
    "over:pager": "쪽 넘기기가 제자리를 넘침",
    "over:bar": "잠긴 줄이 제자리를 넘침",
    "over:stage": "그린 것이 화면 밖으로 넘침",
}
FATAL = ("content", "version", "error")  # 이 까닭으로 못 그린 쪽이 하나라도 있으면 검사에서 떨어진다


def gallery_scenes() -> list[dict]:
    """모아 보기에 넣을 쪽. show.py가 따라가는 주문의 화면과 JS 시험이 그려 보는 화면을, 쪽마다 하나씩.

    쪽마다 브라우저에 보내는 것(view.data)을 그대로 넣는다. 그림의 표(icons)만은 모든 쪽이 같아서 한 번만 적는다.
    evals 폴더의 것은 읽지 않는다.
    """
    import show  # 여기서만 쓴다. show.py는 검사기까지 불러오므로 fixtures와 stamp를 돌릴 때는 읽지 않는다
    from core.menu import Menu
    from tests import situations

    menu = Menu.from_file()
    found = []
    for name, title, spec, order, _, _ in show.with_rejected(menu):  # 주문은 화면을 따라가며 바뀐다. 꺼낸 자리에서 바로 그린다
        found += [(name, n, "show", title, screen) for n, screen in enumerate(situations.all_pages(spec, menu, order))]
    for page in fixture_pages():
        scene, _, n = page.name.rpartition(" #")
        found.append((scene, int(n), page.group, "", page.screen))

    icons, scenes = view.icons(), []
    for scene, n, group, title, screen in found:
        data = view.data(screen)
        if data.pop("icons") != icons:
            raise AssertionError(f"{scene} #{n}: 그림의 표가 다른 쪽과 다름")
        scenes.append({"name": f"{scene} #{n}", "scene": scene, "page": n, "group": group, "title": title,
                       "bg": draw.stage_bg(screen.kind), "data": data})
    names = [scene["name"] for scene in scenes]
    assert len(names) == len(set(names)), "이름이 같은 쪽이 있음"
    return scenes


def gallery_text(scenes: list[dict]) -> str:
    """모아 보기 파일에 적을 글. 빌드한 것이 없으면 FileNotFoundError."""
    js = (view.DIST / "face.js").read_text(encoding="utf-8")
    style = (view.DIST / "face.css").read_text(encoding="utf-8")
    # 묶음은 <script type="text/plain"> 안에 그대로 넣는다. 이 두 가지가 들어 있으면 브라우저가 거기서 잘못 끊는다
    for mark in ("</script", "<!--"):
        if mark in js.lower():
            raise ValueError(f"face.js에 {mark}가 들어 있어 HTML에 끼워 넣을 수 없음")
    paint = {"bar|0": list(draw.paint("bar"))}  # 상자의 모양과 가리킴: 칠해야 하는 (바탕색, 선의 색)
    for scene in scenes:
        for box in _boxes(scene["data"]["view"]):
            paint.setdefault(f"{box['cls']}|{int(box['pointed'])}", list(draw.paint(box["cls"], box["pointed"])))
    setup = {
        "css": draw.piece_css() + "\n" + view.css() + "\n" + style,  # React 쪽에 넣는 꾸밈. views/face.py가 넣는 것과 같다
        "old": draw.piece_css(),  # BUILD 01 쪽에 넣는 꾸밈
        "icons": view.icons(),
        "colors": draw.COLORS,
        "paint": paint,
        "groups": GROUPS,
        "reasons": REASONS,
    }
    parts = {"SETUP": _inside_script(setup), "SCENES": _inside_script(scenes), "BUNDLE": js, "SCRIPT": GALLERY_JS}
    return re.sub(r"__([A-Z]+)__", lambda found: parts[found.group(1)], GALLERY_PAGE)  # 끼워 넣은 글은 다시 훑지 않는다


def gallery() -> int:
    scenes = gallery_scenes()
    try:
        text = gallery_text(scenes)
    except (OSError, ValueError) as error:
        print(f"모아 보기를 쓰지 않음: {error}. face 폴더에서 npm run build를 먼저 돌림")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    GALLERY.write_text(text, encoding="utf-8", newline="\n")
    print(f"{GALLERY}: {len(scenes)}쪽, {len(text.encode('utf-8')):,}바이트를 씀. 브라우저로 이 파일을 열면 됨")
    if view.bundle() is None or stamp_problems():
        print("  알림: 지금의 묶음(face/dist)은 도장이 없거나 맞지 않음. JS 시험을 거친 묶음이 아닐 수 있음")
    return 0


def browsers() -> list[Path]:
    """이 컴퓨터에 있는 크롬과 엣지. 앞의 것부터 써 본다."""
    found = []
    homes = [os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for tail in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
        found += [Path(home) / tail for home in homes if home]
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):  # 윈도우가 아닌 곳
        path = shutil.which(name)
        if path:
            found.append(Path(path))
    return [path for path in found if path.is_file()]


def browser_report(browser: Path, budget: int) -> dict | None:
    """그 브라우저를 창 없이 띄워 모아 보기의 ?report=1을 열고, 다 그린 뒤의 문서에서 보고서를 읽는다. 못 받으면 None.

    브라우저는 문서를 내놓고 스스로 끝난다. 쓰던 브라우저의 설정을 건드리지 않게 빈 설정 폴더를 따로 준다.
    """
    with tempfile.TemporaryDirectory(prefix="face-accept-", ignore_cleanup_errors=True) as folder:
        dumped = Path(folder) / "dom.html"
        command = [
            str(browser), "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            f"--user-data-dir={Path(folder) / 'profile'}", "--window-size=1920,1080", f"--virtual-time-budget={budget}",
            "--dump-dom", GALLERY.as_uri() + "?report=1",
        ]
        try:
            with dumped.open("wb") as out:  # 관이 아니라 파일에 받는다. 브라우저가 띄운 것들이 관을 쥐고 있어도 기다리지 않게
                subprocess.run(command, stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=PATIENCE)
            text = dumped.read_text(encoding="utf-8", errors="replace")
        except (OSError, subprocess.TimeoutExpired):
            return None
    found = re.search(r'<pre id="report"[^>]*>(.*?)</pre>', text, re.DOTALL)
    try:
        report = json.loads(html.unescape(found.group(1))) if found else None
    except ValueError:
        return None
    return report if isinstance(report, dict) else None


def reason_kind(why: str) -> str:
    """까닭의 종류. "content:12"는 content, "error:..."는 error, 넘침은 어디서 넘쳤는지까지."""
    return why if why.startswith("over:") else why.split(":")[0]


def accept_problems(report: dict) -> list[str]:
    """검사에서 떨어지는 까닭. 빈 목록이면 통과다. 넘쳐서(over) BUILD 01로 바꿔 그린 쪽은 까닭으로 치지 않는다."""
    if not report.get("done"):
        return [f"브라우저가 그리다가 멈춤: {str(report.get('error', '까닭을 받지 못함'))[:300]}"]
    found = []
    rows = report["rows"]
    if not rows:
        found.append("그려 본 쪽이 없음")
    silent = [row["name"] for row in rows if row["by"] not in ("react", "build01")]
    if silent:
        found.append(f"누가 그렸는지 답이 없는 쪽이 {len(silent)}쪽 있음({', '.join(silent[:3])})")
    off = [row["name"] for row in rows if row["by"] in ("react", "build01") and row["font"] != "ok"]
    if off:
        found.append(f"글꼴의 폭이 Python의 계산과 다르거나 재지 못한 쪽이 {len(off)}쪽 있음({', '.join(off[:3])}). "
                     "Noto Sans KR 글꼴이 없으면 이렇게 됨")
    for kind in FATAL:
        bad = [row["name"] for row in rows if any(reason_kind(why) == kind for why in row["why"])]
        if bad:
            found.append(f"{REASONS[kind]}({kind}): {len(bad)}쪽({', '.join(bad[:3])})")
    known = set(REASONS)
    odd = sorted({why for row in rows for why in row["why"] if reason_kind(why) not in known})
    if odd:
        found.append(f"모르는 까닭으로 못 그린 쪽이 있음({', '.join(odd[:3])})")
    colours = report["colours"]
    if colours["wrong"]:
        first = "; ".join(f"{bad['name']}의 {bad['what']}: {bad['want']}이어야 하는데 {bad['got']}" for bad in colours["bad"][:3])
        found.append(f"색이 표(core/draw.py)와 다른 곳이 {colours['wrong']}곳 있음({first})")
    elif not colours["inks"] or not colours["paints"]:
        found.append("색을 한 곳도 견주지 못함")
    return found


def accept() -> int:
    if gallery() != 0:
        return 1
    found = browsers()
    if not found:
        print("크롬이나 엣지를 찾지 못함. 브라우저로 out/face/index.html을 열어 눈으로 봄")
        return 1
    browser, report = found[0], None
    for browser in found:
        for budget in (BUDGET, 3 * BUDGET):  # 느린 컴퓨터에서는 시간을 더 주고 한 번 더 해 본다
            report = browser_report(browser, budget)
            if report is not None and (report.get("done") or report.get("error")):
                break
        if report is not None:
            break
    if report is None:
        print(f"브라우저({found[-1].name})에서 보고서를 받지 못함")
        return 1
    ACCEPTED.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    problems = accept_problems(report)
    if report.get("done"):
        print(accept_summary(report, browser))
    if problems:
        print("브라우저 검사 탈락.")
        for why in problems:
            print(f"  {why}")
        return 1
    print("브라우저 검사 통과: 글꼴이 맞고, 잘못 그리거나 그리다 멈춘 쪽이 없고, 색이 표와 같음")
    return 0


def accept_summary(report: dict, browser: Path) -> str:
    """받은 보고서를 몇 줄로."""
    rows = report["rows"]
    react = [row for row in rows if row["by"] == "react"]
    fell = [row for row in rows if row["by"] == "build01"]
    width, height = report["window"]
    lines = [f"{browser.name}(창 없이, {width}x{height})로 {len(rows)}쪽을 그려 봄. 보고서: {_short(ACCEPTED)}",
             f"React가 그린 쪽 {len(react)}, BUILD 01로 바꿔 그린 쪽 {len(fell)}"]
    counts: dict[str, int] = {}
    for row in fell:
        for kind in dict.fromkeys(reason_kind(why) for why in row["why"]):
            counts[kind] = counts.get(kind, 0) + 1
    for kind, count in sorted(counts.items()):
        lines.append(f"  까닭 {kind}({REASONS.get(kind, '모르는 까닭')}): {count}쪽")
    # 틀이 스스로 자리가 모자란다고 한 화면(short)은 검사기가 막아서 손님에게 가지 않는다. 그런 쪽이 넘치는 것은 그럴 만하다
    short = [row["name"] for row in fell if row["short"]]
    fits = [row for row in fell if not row["short"]]
    if short:
        lines.append(f"  그 가운데 틀도 자리가 모자란다고 한 쪽(손님에게 가지 않는 화면) {len(short)}쪽:")
        lines += [f"    {', '.join(short[at:at + 4])}" for at in range(0, len(short), 4)]
    if fits:
        lines.append(f"  틀은 다 들어간다고 했는데 브라우저에서는 넘친 쪽 {len(fits)}쪽(순서 2에서 볼 것):")
        lines += [f"    {row['name']}: {', '.join(row['why'])}" for row in fits]
    fonts = sum(row["font"] == "ok" for row in rows)
    lines.append(f"글꼴: {len(rows)}쪽 가운데 {fonts}쪽에서 폭이 Python의 계산과 같음")
    colours = report["colours"]
    lines.append(f"색: 글과 그림 {colours['inks']:,}곳, 상자와 바탕 {colours['paints']:,}곳을 표와 견줌. 다른 곳 {colours['wrong']}곳")
    return "\n".join(lines)


def _inside_script(value) -> str:
    """HTML의 <script> 안에 넣을 JSON. 브라우저가 글 속의 </나 <!--를 태그로 읽지 않게 적는다. JSON으로는 같은 값이다."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text.replace("</", "<\\/").replace("<!--", "\\u003c!--")


GALLERY_PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>얼굴 화면 모아 보기: BUILD 01과 React</title>
<style>
*{box-sizing:border-box;margin:0}
body{font-family:"Noto Sans KR","Malgun Gothic",sans-serif;background:#E8EDF4;color:#12203A;padding:24px;line-height:1.5}
h1{font-size:24px}
#top p{max-width:72em;margin-top:6px}
#tally{font-weight:700;white-space:pre-line}
#tools{display:flex;flex-wrap:wrap;gap:8px 22px;align-items:center;margin-top:12px}
#tools label{display:flex;gap:6px;align-items:center}
select,input{font:inherit}
#cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,var(--card,860px)),1fr));gap:18px;margin-top:18px}
.card{background:#FFFFFF;border:2px solid #12203A;border-radius:8px;padding:12px;min-width:0}
.card.fell{border-style:dashed}
.card h2{font-size:16px}
.card h2 span{font-weight:400}
.card h2 a{font-weight:400;color:inherit;margin-left:10px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:8px}
figure{min-width:0}
figcaption{font-size:14px}
.says{margin-top:8px;font-size:15px}
body.over .pair{grid-template-columns:1fr}
body.over figure{grid-area:1/1}
body.over figure+figure{opacity:var(--mix,.5)}
body.over figcaption{display:none}
body.bare{padding:0;background:none}
body.bare>:not(.host){display:none!important}
</style>
</head>
<body>
<header id="top">
<h1>얼굴 화면 모아 보기</h1>
<p>같은 화면을 두 가지로 그렸습니다. 왼쪽은 BUILD 01(틀이 정한 자리에 그대로 놓은 그림)이고 오른쪽은 React(브라우저가 자리를 잡은 그림)입니다.
React는 그린 것을 화면에 내보내기 전에 스스로 살핍니다. 걸리면 오른쪽에도 BUILD 01의 그림이 나오고, 그 까닭이 쪽 아래에 적힙니다. 그런 쪽은 테두리가 점선입니다.</p>
<p id="tally">그리는 중입니다.</p>
<div id="tools">
<label>묶음 <select id="group"><option value="">모두</option></select></label>
<label>그린 쪽 <select id="by"><option value="">모두</option><option value="react">React가 그린 쪽</option><option value="build01">BUILD 01로 바꿔 그린 쪽</option></select></label>
<label>이름 찾기 <input id="find" type="search" size="18"></label>
<label>크기 <select id="size"><option value="860px">보통</option><option value="560px">작게</option><option value="100%">크게</option></select></label>
<label><input id="over" type="checkbox"> 겹쳐 보기</label>
<label>React의 진하기 <input id="mix" type="range" min="0" max="100" value="50"></label>
</div>
</header>
<main id="cards"></main>
<pre id="report" hidden></pre>
<script type="application/json" id="setup">__SETUP__</script>
<script type="application/json" id="scenes">__SCENES__</script>
<script type="text/plain" id="bundle">__BUNDLE__</script>
<script type="module">
__SCRIPT__
</script>
</body>
</html>
"""

GALLERY_JS = r"""// 얼굴 화면 모아 보기. show_face.py가 화면과 묶음(face.js)을 이 파일 하나에 넣었다. 서버 없이 file://로 연다.
//
//   그냥 열면                      모든 쪽을 BUILD 01과 React로 나란히
//   ?scene=이름&page=0             그 쪽만(page를 빼면 그 화면의 모든 쪽)
//   ?scene=이름&page=0&bare=1      그 쪽의 React 무대 하나만, 줄이지 않고. 재 볼 때 쓴다. window.__face = {facts, view, root, drawn}
//   ?scene=이름&page=0&bare=1&old=1  그 쪽의 BUILD 01 무대 하나만, 줄이지 않고
//   ?report=1                      모든 쪽을 그려 보고 결과를 <pre id="report">에 JSON으로 적는다. show_face.py accept가 읽는다

const read = (id) => document.getElementById(id).textContent
const ask = new URLSearchParams(location.search)
const REPORT = ask.get('report') === '1'
const tally = document.getElementById('tally')

let reported = false // 보고서를 다 적었다

/** 멈췄을 때. 까닭을 화면에 적고, 보고서를 기다리는 쪽에도 알린다 */
function stop(error) {
  const why = String(error?.stack ?? error?.message ?? error)
  if (why.includes('ResizeObserver loop')) return // 칸의 높이를 맞추다 보면 브라우저가 내는 알림. 멈춘 것이 아니다
  tally.textContent = '멈춤: ' + why
  if (REPORT && !reported) document.getElementById('report').textContent = JSON.stringify({ done: false, error: why })
}
addEventListener('error', (event) => stop(event.error ?? event.message))
addEventListener('unhandledrejection', (event) => stop(event.reason))

const setup = JSON.parse(read('setup'))
const scenes = JSON.parse(read('scenes'))
// 묶음은 Streamlit이 하듯이 Blob 주소에서 읽어 들이고, 기본으로 내보낸 함수 하나를 부른다
const face = (await import(URL.createObjectURL(new Blob([read('bundle')], { type: 'text/javascript' })))).default
await document.fonts.ready

/** Streamlit이 만드는 것과 같은 모양의 그림자 뿌리. div > [div(html), style] */
function shadow(el, inside, css) {
  const root = el.attachShadow({ mode: 'open' })
  root.innerHTML = '<div><div>' + inside + '</div><style></style></div>'
  root.querySelector('style').textContent = css
  return root
}

/** React 쪽. Streamlit이 부르는 함수를 같은 것들을 넘겨 부른다. 누가 그렸는지(drawn)와 누른 곳(touch)은 heard가 받는다 */
function react(el, scene, bare, heard) {
  const root = shadow(el, '<div class="wrap face2"></div>', setup.css)
  const data = { ...scene.data, icons: setup.icons }
  if (bare) data.bare = true
  face({
    name: 'robot_face_react', key: 'gallery', data, parentElement: root,
    setStateValue: (name, value) => heard(name, value),
    setTriggerValue: (name, value) => heard(name, value),
  })
  return root
}

/** BUILD 01 쪽. 지금의 얼굴 화면(views/face.py)이 하듯이 무대를 넣고 칸의 폭에 맞춰 줄인다 */
function build01(el, scene, bare) {
  const root = shadow(el, '<div class="wrap"></div>', setup.old)
  const wrap = root.querySelector('.wrap')
  wrap.innerHTML = scene.data.stage
  const stage = wrap.firstElementChild
  const { w, h } = scene.data.view.stage
  const fit = () => {
    const k = bare ? 1 : wrap.clientWidth / w
    stage.style.transform = 'scale(' + k + ')'
    wrap.style.height = h * k + 'px'
  }
  fit()
  new ResizeObserver(fit).observe(wrap)
  return root
}

/** 까닭의 종류. "content:12"는 content, 넘침은 어디서 넘쳤는지까지 */
const kind = (why) => (why.startsWith('over:') ? why : why.split(':')[0])

/** 쪽 아래에 적는 말 */
function says(row) {
  const drawn = row.drawn
  const notes = []
  if (!drawn) notes.push('아직 답이 없음')
  else {
    const font = { ok: '글꼴의 폭이 계산과 같음', off: '글꼴의 폭이 계산과 다름', unseen: '글꼴은 아직 재지 못함' }[drawn.font]
    if (drawn.by === 'react') notes.push('React가 그림. ' + font)
    else notes.push('React가 그리지 못해 BUILD 01의 그림을 보여 줌. 까닭: '
      + drawn.why.map((why) => (setup.reasons[kind(why)] ?? '모르는 까닭') + '(' + why + ')').join(', ') + '. ' + font)
  }
  const short = row.scene.data.view.short.length
  if (short) notes.push('틀도 자리가 모자란다고 한 화면(' + short + '곳). 검사기가 막아서 손님에게는 가지 않음')
  if (row.touch) notes.push('마지막으로 누른 곳: ' + row.touch.act)
  return notes.join(' / ')
}

const link = (scene, more) => '?scene=' + encodeURIComponent(scene.scene) + '&page=' + scene.page + more

/** 쪽 하나의 칸. 이름, 두 그림이 들어갈 자리, 아래에 적는 말 */
function card(scene) {
  const el = document.createElement('article')
  el.className = 'card'
  el.innerHTML = '<h2><b></b> <span></span><a>이 쪽만</a><a>React만 제 크기로</a><a>BUILD 01만 제 크기로</a></h2>'
    + '<div class="pair"><figure><figcaption>BUILD 01</figcaption><div class="host"></div></figure>'
    + '<figure><figcaption>React</figcaption><div class="host"></div></figure></div><p class="says"></p>'
  el.querySelector('b').textContent = scene.name
  el.querySelector('span').textContent = [setup.groups[scene.group], scene.title].filter(Boolean).join(', ')
  const [one, alone, old] = el.querySelectorAll('a')
  one.href = link(scene, '')
  alone.href = link(scene, '&bare=1')
  old.href = link(scene, '&bare=1&old=1')
  return el
}

/** 맨 위의 셈. 몇 쪽을 누가 그렸고, 바꿔 그린 까닭은 무엇인가 */
function count(rows, done) {
  const by = (who) => rows.filter((row) => row.drawn?.by === who).length
  const why = {}
  for (const row of rows) for (const one of new Set((row.drawn?.why ?? []).map(kind))) why[one] = (why[one] ?? 0) + 1
  const reasons = Object.keys(why).sort().map((one) => (setup.reasons[one] ?? '모르는 까닭') + '(' + one + ') ' + why[one] + '쪽')
  const fonts = rows.filter((row) => row.drawn && row.drawn.font !== 'ok').length
  tally.textContent = (done < rows.length ? '그리는 중입니다. ' + done + '/' : '모두 ') + rows.length + '쪽. React가 그린 쪽 ' + by('react')
    + ', BUILD 01로 바꿔 그린 쪽 ' + by('build01') + (reasons.length ? '\n바꿔 그린 까닭: ' + reasons.join(', ') : '')
    + (fonts ? '\n글꼴의 폭이 계산과 다르거나 재지 못한 쪽 ' + fonts + '쪽' : '')
}

/** React가 그린 무대의 색을 표(core/draw.py)와 견준다. 글과 그림의 색, 상자의 바탕과 선, 무대의 바탕 */
function colours(rows) {
  const dab = document.body.appendChild(document.createElement('i'))
  const shade = (name) => {
    if (!name) return 'rgba(0, 0, 0, 0)' // 칠하지 않음
    dab.style.color = setup.colors[name]
    return getComputedStyle(dab).color
  }
  const found = { inks: 0, paints: 0, wrong: 0, bad: [] }
  const differ = (row, what, want, got) => {
    if (want === got) return
    found.wrong += 1
    if (found.bad.length < 20) found.bad.push({ name: row.scene.name, what, want, got })
  }
  for (const row of rows) {
    const stage = row.root?.querySelector('.stage2')
    if (!stage) continue // BUILD 01로 바꿔 그린 쪽
    found.paints += 1
    differ(row, '무대의 바탕', shade(row.scene.bg), getComputedStyle(stage).backgroundColor)
    for (const el of stage.querySelectorAll('[data-fg]')) {
      found.inks += 1
      differ(row, (el.dataset.where || el.dataset.icon || el.textContent) + '의 색', shade(el.dataset.fg), getComputedStyle(el).color)
    }
    for (const el of stage.querySelectorAll('[data-cls]')) {
      const [bg, line] = setup.paint[el.dataset.cls + '|' + (el.hasAttribute('data-pointed') ? 1 : 0)] ?? ['?', '?']
      const what = (el.dataset.where || el.dataset.cls || '모양 없는 상자')
      found.paints += 1
      differ(row, what + '의 바탕', shade(bg), getComputedStyle(el).backgroundColor)
      const edge = getComputedStyle(el, '::after')
      const sides = ['Top', 'Right', 'Bottom', 'Left'].filter((side) => edge['border' + side + 'Width'] !== '0px')
      if (!line) differ(row, what + '의 선', '없음', sides.length ? '있음' : '없음')
      else if (!sides.length) differ(row, what + '의 선', '있음', '없음')
      else for (const side of sides) differ(row, what + '의 선', shade(line), edge['border' + side + 'Color'])
    }
  }
  dab.remove()
  return found
}

/** accept가 읽는 보고서 */
function report(rows) {
  return {
    v: 1, done: true, agent: navigator.userAgent, window: [innerWidth, innerHeight],
    colours: colours(rows),
    rows: rows.map((row) => ({
      name: row.scene.name, group: row.scene.group, by: row.drawn?.by ?? '', why: row.drawn?.why ?? [], font: row.drawn?.font ?? '',
      short: row.scene.data.view.short.length, mounts: row.root?.querySelector('.wrap')?.dataset.mounts ?? '',
    })),
  }
}

const wanted = ask.get('scene')
const page = ask.get('page')
const shown = scenes.filter((scene) => (wanted === null || scene.scene === wanted) && (page === null || String(scene.page) === page))
if (shown.length === 0) throw new Error('그런 쪽이 없음: ' + wanted + (page === null ? '' : ' #' + page))

if (ask.get('bare') === '1') {
  // 무대 하나만, 줄이지 않고. 창이 무대보다 작아도 무대는 제 크기(1920x1080)다
  const scene = shown[0]
  document.body.className = 'bare'
  const el = document.body.appendChild(document.createElement('div'))
  el.className = 'host'
  el.style.width = scene.data.view.stage.w + 'px'
  if (ask.get('old') === '1') build01(el, scene, true)
  else {
    const kept = { facts: face.facts, view: scene.data.view, root: null, drawn: null }
    window.__face = kept
    kept.root = react(el, scene, true, (name, value) => {
      if (name === 'drawn') kept.drawn = value
    })
  }
  document.title = scene.name
} else {
  const cards = document.getElementById('cards')
  const rows = shown.map((scene) => ({ scene, el: cards.appendChild(card(scene)), drawn: null, touch: null, root: null }))
  let done = 0
  const tell = (row) => {
    row.el.querySelector('.says').textContent = says(row)
    row.el.classList.toggle('fell', row.drawn?.by === 'build01')
  }

  // BUILD 01 쪽은 그 칸이 화면 가까이에 올 때 그린다. 보고서만 낼 때는 그리지 않는다
  const waiting = new Map()
  const near = new IntersectionObserver((seen) => {
    for (const one of seen) {
      if (!one.isIntersecting) continue
      near.unobserve(one.target)
      build01(one.target, waiting.get(one.target), false)
    }
  }, { rootMargin: '900px' })

  // 고르기
  const pick = (id) => document.getElementById(id)
  for (const group of new Set(rows.map((row) => row.scene.group))) pick('group').add(new Option(setup.groups[group] ?? group, group))
  const filter = () => {
    for (const row of rows) {
      row.el.hidden = (pick('group').value !== '' && row.scene.group !== pick('group').value)
        || (pick('by').value !== '' && row.drawn?.by !== pick('by').value)
        || !row.scene.name.includes(pick('find').value.trim())
    }
  }
  for (const id of ['group', 'by', 'find']) pick(id).addEventListener('input', filter)
  pick('size').addEventListener('input', () => cards.style.setProperty('--card', pick('size').value))
  pick('over').addEventListener('input', () => document.body.classList.toggle('over', pick('over').checked))
  pick('mix').addEventListener('input', () => document.body.style.setProperty('--mix', String(pick('mix').value / 100)))
  if (shown.length <= 4) cards.style.setProperty('--card', '100%')

  for (const row of rows) {
    const [old, fresh] = row.el.querySelectorAll('.host')
    row.root = react(fresh, row.scene, false, (name, value) => {
      if (name === 'drawn') row.drawn = value
      if (name === 'touch') row.touch = value
      tell(row)
      if (done === rows.length) count(rows, done)
    })
    tell(row)
    if (!REPORT) {
      waiting.set(old, row.scene)
      near.observe(old)
    }
    done += 1
    if (done % 20 === 0) {
      count(rows, done)
      await new Promise((next) => setTimeout(next)) // 그리는 동안에도 화면이 멈추지 않게 숨을 돌린다
    }
  }
  count(rows, done)

  if (REPORT) {
    await new Promise((next) => setTimeout(next, 100))
    document.getElementById('report').textContent = JSON.stringify(report(rows))
    reported = true
    for (const id of ['setup', 'scenes', 'bundle']) document.getElementById(id).remove() // 내놓는 문서가 가벼워지게
    document.title = 'done'
  }
}
"""


# 명령: 하는 일
COMMANDS = {"fixtures": fixtures, "stamp": stamp, "gallery": gallery, "accept": accept}


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in COMMANDS:
        print(__doc__)
        return 2
    return COMMANDS[argv[0]]()


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
