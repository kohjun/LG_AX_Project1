"""브라우저 화면이 쓰는 것들. 끼워 넣는 화면 조각, n8n이 부르는 검사 창구, 모든 것을 잇는 홀, 그리고 화면이 뜨는지."""

import hashlib
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

import check
import hook
from core import view
from core.draw import html, piece, piece_css
from core.menu import Menu
from core.table import Table
from views.hall import TABLES, Hall, find_webhook

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def menu():
    return Menu.from_file()


@pytest.fixture
def hall(monkeypatch):
    monkeypatch.delenv("ORDER_ROBOT_WEBHOOK", raising=False)
    return Hall(conn=None, model=None, webhook="")


# 화면 조각


def test_the_piece_holds_the_same_stage_as_the_whole_page(menu):
    table = Table(menu)
    table.start()
    screen = table.screen()
    drawn = piece(screen)
    assert (drawn["width"], drawn["height"]) == (screen.width, screen.height)
    assert drawn["stage"].count("<button") == len(screen.targets) == html(screen).count("<button")
    for target in screen.targets:
        assert f'data-act="{target.act}"' in drawn["stage"]
    assert drawn["stage"].startswith('<main id="stage" class="menu_list" lang="ko"')
    css = piece_css()
    assert css.startswith(".wrap{--") and "#stage" in css and "__FONT__" not in css and "__SHAPES__" not in css


# n8n이 부르는 검사 창구


def test_the_check_summary_says_what_to_look_at_first(menu):
    good = hook.summary(check.run(menu), "file")
    assert good["pass"] and good["failed_count"] == 0 and good["menu_from"] == "file"
    assert good["text"] == f"기본 화면 {good['checked']}가지, {good['pages']}쪽 가운데 탈락 0가지."
    bad = hook.summary({"pass": False, "checked": 3, "pages": 5, "rows": [], "failed": [
        {"screen": "cart", "lang": "en", "fails": [{"id": "C7", "where": "cart 2쪽", "got": "", "need": ""}]}]})
    assert bad["failed_count"] == 1 and bad["text"].endswith("먼저 볼 곳: en cart (C7 cart 2쪽)")


def test_the_hook_answers_health_and_check_and_nothing_else(monkeypatch):
    monkeypatch.setattr(hook, "checked", lambda: {"pass": True, "text": "탈락 0가지."})
    server = ThreadingHTTPServer(("127.0.0.1", 0), hook.Handler)
    monkeypatch.setattr(hook.Handler, "log_message", lambda *args: None)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/health", timeout=5) as answer:
            assert json.load(answer) == {"ok": True}
        request = urllib.request.Request(base + "/check", data=b"{}", method="POST")
        with urllib.request.urlopen(request, timeout=5) as answer:
            assert json.load(answer) == {"pass": True, "text": "탈락 0가지."}
        for method, path in (("POST", "/orders"), ("GET", "/check")):
            with pytest.raises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(urllib.request.Request(base + path, data=b"{}" if method == "POST" else None, method=method), timeout=5)
            assert caught.value.code == 404
    finally:
        server.shutdown()
        server.server_close()


def test_the_hook_reads_the_menu_file_when_the_database_is_off(monkeypatch):
    from core import db

    def no_database(*args, **kwargs):
        raise OSError("꺼짐")

    monkeypatch.setattr(db, "connect", no_database)
    result = hook.checked()
    assert result["menu_from"] == "file" and result["pass"]
    assert hook.main(["not-a-port"]) == 2


# 홀


def test_the_hall_runs_with_no_database_no_ai_and_no_n8n(hall):
    assert hall.conn is None and hall.model is None and hall.ai is None and hall.notifier.url == ""
    assert tuple(hall.floor.tables) == TABLES and hall.floor.maker is not None
    hall.floor.call(1)
    hall.floor.tick()
    hall.floor.robot._arrive_at = 0
    hall.floor.tick()
    assert hall.floor.say("비빔밥 하나 주세요")["maker"]["route"] == "known"  # AI가 없어도 아는 말은 듣는다
    turn = hall.floor.say("오늘 기분에 맞는 걸로 주세요")
    assert turn["maker"]["route"] == "none" and hall.floor.unheard[0]["text"] == "오늘 기분에 맞는 걸로 주세요"
    assert hall.send_unheard() == 1 and hall.floor.unheard == [] and hall.send_unheard() == 0
    assert hall.alerts()[0]["kind"] == "unheard" and hall.alerts()[0]["facts"]["says"] == ["오늘 기분에 맞는 걸로 주세요"]


def test_changing_the_menu_checks_the_screens_and_tells_the_inbox(hall):
    old = hall.menu
    assert hall.change_menu({"M012": {"price": 9000, "sold_out": False}}) == []  # 바뀐 것이 없다
    told = hall.change_menu({"M012": {"price": 9500}, "M010": {"sold_out": True}})
    assert told == ["된장찌개 값 9,000원 → 9,500원", "김치찌개 품절"]
    assert hall.menu is not old and old.get("M012").price == 9000  # 쓰던 메뉴판은 건드리지 않는다
    assert hall.floor.menu.get("M012").price == 9500 and hall.floor.menu.get("M010").sold_out
    newest, older = hall.alerts()[:2]
    assert (older["kind"], older["text"]) == ("menu_changed", "된장찌개 값 9,000원 → 9,500원, 김치찌개 품절")
    assert newest["kind"] == "screen_check" and newest["facts"]["passed"] is True and "탈락 0가지" in newest["text"]
    with pytest.raises(Exception):
        hall.change_menu({"M999": {"price": 1}})
    result = hall.check()
    assert result["pass"] and result["rows"] and result["checked"] == len(result["rows"])


def test_the_owner_can_make_the_virtual_terminal_decline(hall):
    from core.pay import DECLINED

    hall.set_pay_next(DECLINED)
    assert hall.pay_next == DECLINED and hall.gateway.request(1000, "card").status == DECLINED


def test_the_hall_writes_to_the_database_it_is_given_and_survives_when_it_breaks(hall):
    class Broken:
        def execute(self, *args, **kwargs):
            raise OSError("끊김")

    hall.conn = Broken()
    hall.notifier.send("staff_call", 2, "부름")
    assert hall.db_error == "OSError" and hall.notifier.recent[-1]["kind"] == "staff_call"
    assert hall._db(lambda db, conn: db.alerts(conn), "없음") == "없음"


def test_the_alert_address_is_what_was_asked_for_or_the_n8n_found_on_this_computer(monkeypatch):
    class Health(hook.Handler):
        def do_GET(self):
            self._answer(200 if self.path == "/healthz" else 404, {"status": "ok"})

    monkeypatch.setattr(Health, "log_message", lambda *args: None)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Health)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        monkeypatch.delenv("ORDER_ROBOT_WEBHOOK", raising=False)
        assert find_webhook(here) == here + "/webhook/order-robot"
        monkeypatch.setenv("ORDER_ROBOT_WEBHOOK", "off")
        assert find_webhook(here) == ""
        monkeypatch.setenv("ORDER_ROBOT_WEBHOOK", "http://other.test/hook")
        assert find_webhook(here) == "http://other.test/hook"
    finally:
        server.shutdown()
        server.server_close()
    monkeypatch.delenv("ORDER_ROBOT_WEBHOOK", raising=False)
    assert find_webhook(here) == ""  # 꺼져 있으면 알림함에 바로 넣는다


def test_the_check_hook_can_be_opened_inside_another_program_and_gives_way_when_the_port_is_taken():
    first = hook.serve_in_background(0)
    try:
        port = first.server_address[1]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as answer:
            assert json.load(answer) == {"ok": True}
        assert hook.serve_in_background(port) is None
    finally:
        first.shutdown()
        first.server_close()


def test_the_hall_keeps_time_with_no_page_open(hall):
    hall.floor.robot.travel = 0.05
    stop = hall.keep_time(every=0.01)
    try:
        hall.floor.call(3)
        for _ in range(200):
            if hall.floor.at == 3:
                break
            threading.Event().wait(0.01)
        assert hall.floor.at == 3 and hall.clock_error is None  # 아무도 화면을 보지 않아도 로봇이 도착했다
    finally:
        stop.set()


# 화면이 뜨는가


@pytest.fixture
def app(monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("ORDER_ROBOT_DB", "off")
    monkeypatch.delenv("EXAONE_API_KEY", raising=False)
    monkeypatch.setenv("ORDER_ROBOT_WEBHOOK", "off")
    import streamlit

    streamlit.cache_resource.clear()
    yield testing.AppTest
    streamlit.cache_resource.clear()


def test_the_face_page_opens_and_a_table_can_call_the_robot(app):
    at = app.from_file(APP, default_timeout=60).run()
    assert not at.exception
    said = " ".join(each.value for each in at.sidebar.markdown)
    assert "데이터베이스: 꺼짐" in said and "AI: 없음" in said and "알림함에 바로 넣음" in said
    assert [button.label for button in at.button if button.key and button.key.startswith("call")] == ["1번", "2번", "3번"]
    at.button(key="call2").click().run()
    assert not at.exception
    assert any("2번 테이블" in each.value for each in at.markdown)


def test_the_owner_page_opens_with_the_menu_the_check_and_the_records(app):
    def owner_page():
        from views import owner

        owner.page()

    at = app.from_function(owner_page, default_timeout=60).run()
    assert not at.exception
    assert [tab.label for tab in at.tabs] == ["메뉴", "검사 보고서", "알림", "기록"]
    numbers = {metric.label: metric.value for metric in at.metric}
    assert numbers["탈락"] == "0가지" and numbers["검사한 상황"].endswith("가지")
    assert any("데이터베이스가 꺼져 있어" in each.value for each in at.info)


# 얼굴을 그리는 쪽: BUILD 01과 React. 브라우저의 코드는 시험에서 돌지 않으므로 Python이 정하는 것만 본다

SIDE = ("BUILD 01이 그린 화면입니다", "React가 그린 화면입니다", "React에 화면을 맡겼습니다")  # 그리는 쪽을 알리는 한 줄의 첫머리


class Mounted:
    """얼굴을 그리는 부품 앞에 서서, 받은 것을 적어 두고 진짜 부품에 그대로 넘긴다.

    drawn이나 touches에 넣어 둔 것이 있으면 브라우저가 보낸 것처럼 돌려준다.
    drawn은 바꿀 때까지 남아 있고(상태), touches는 넣은 차례대로 한 번씩만 나온다(누름).
    """

    def __init__(self, mount):
        self.mount, self.calls, self.drawn, self.touches = mount, [], None, []

    def __call__(self, **given):
        self.calls.append(given)
        result = self.mount(**given)
        if self.drawn is None and not self.touches:
            return result
        return SimpleNamespace(touch=self.touches.pop(0) if self.touches else None, drawn=self.drawn)


@pytest.fixture
def faces(app, monkeypatch):
    """얼굴 화면이 부르는 두 부품(BUILD 01, React)을 지켜본다.

    빌드한 React 화면(face/dist)이 있든 없든 같은 시험이 되도록, React 쪽은 가짜 묶음으로 올린다.
    시간은 저절로 흐르지 않는다. clock[0]을 고쳐서 흐르게 한다.
    """
    from views import face

    fake = view.Bundle(js="export default function () {}", css=".stage2{display:grid}", stamp={})
    watch = SimpleNamespace(face=face, old=Mounted(face.FACE), new=Mounted(face._react(fake)), screens=[], clock=[1000.0])
    monkeypatch.setattr(face, "FACE", watch.old)
    monkeypatch.setattr(face, "FACE2", watch.new)
    monkeypatch.setattr(face, "piece", lambda screen: watch.screens.append(screen) or piece(screen))  # 그린 화면을 적어 둔다
    monkeypatch.setattr(face, "_now", lambda: watch.clock[0])
    yield watch
    face._react(face.BUNDLE)  # 가짜로 올린 것을 진짜로 되돌린다(진짜가 있을 때만)


def side(at) -> str:
    """그리는 쪽을 알리는 한 줄. 언제나 꼭 하나 있다."""
    lines = [each.value for each in at.caption if each.value.startswith(SIDE)]
    assert len(lines) == 1, lines
    return lines[0]


def sent(at):
    """브라우저로 보낸 얼굴 부품. Streamlit이 실어 보내는 그대로이고, 한 번에 꼭 하나다."""
    found = [each.proto for each in at.get("bidi_component")]
    assert len(found) == 1, [each.component_name for each in found]
    return found[0]


def build01(screen) -> dict:
    """BUILD 01의 부품이 받는 것. BUILD 02를 더하기 전과 같아야 한다."""
    drawn = piece(screen)
    return {**drawn, "sig": hashlib.md5(drawn["stage"].encode("utf-8")).hexdigest()}


def test_the_face_page_draws_build01_unless_react_is_asked_for(app, faces, monkeypatch):
    """아무것도 고르지 않으면 BUILD 01이 예전 그대로 그린다. 빌드한 React 화면이 있어도, 없어도."""
    face, old, new = faces.face, faces.old, faces.new
    assert face.DRAW == "build01"
    at = app.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert new.calls == [] and len(old.calls) == 1 and sent(at).component_name == "robot_face"
    assert old.calls[0]["data"] == build01(faces.screens[-1]) and old.calls[0]["key"] == "robot_face"
    assert sorted(old.calls[0]) == ["data", "key", "on_touch_change"]
    assert (sent(at).html_content, sent(at).css_content) == ('<div class="wrap"></div>', piece_css()) and sent(at).js_content == face.JS
    pick = at.radio(key="face_pick")
    assert pick.label == "화면을 그리는 쪽" and pick.options == ["BUILD 01(검사한 그림)", "React(BUILD 02, 자리는 아직 재지 않음)"]
    assert pick.value == "build01" and not pick.disabled  # 빌드한 것이 있으니 React를 고를 수는 있다
    assert side(at).startswith(SIDE[0]) and "검사기가 본 그림" in side(at)
    assert any("테이블을 골라 로봇을 부르면" in each.value for each in at.caption)  # 전부터 있던 설명도 그대로 나온다

    # 빌드한 React 화면이 없으면 고를 수 없다. 골라 둔 적이 있어도 BUILD 01이 그리고, 무엇을 돌리면 되는지 알려 준다
    monkeypatch.setattr(face, "FACE2", None)
    at = app.from_file(APP, default_timeout=60)
    at.session_state["face_want"] = "react"
    at.run()
    assert not at.exception
    assert new.calls == [] and len(old.calls) == 2 and old.calls[1]["data"] == build01(faces.screens[-1])
    assert sent(at).component_name == "robot_face"
    pick = at.radio(key="face_pick")
    assert pick.value == "build01" and pick.disabled
    assert side(at).startswith(SIDE[0]) and "npm run build" in side(at) and "다시 띄우면" in side(at)


def test_the_face_page_opens_with_react_and_keeps_build01_when_the_view_cannot_be_made(app, faces, monkeypatch):
    """React를 고르면 React의 부품이 view를 받는다. view를 만들 수 없는 화면은 오류 없이 BUILD 01이 그리고, 까닭을 적는다."""
    old, new = faces.old, faces.new
    at = app.from_file(APP, default_timeout=60)
    at.session_state["face_want"] = "react"
    at.run()
    assert not at.exception
    message = view.data(faces.screens[-1])
    assert old.calls == [] and len(new.calls) == 1 and sent(at).component_name == "robot_face_react"  # 한 번에 한쪽만 부른다
    assert new.calls[0]["data"] == message and new.calls[0]["key"] == "robot_face_react"
    assert sorted(new.calls[0]) == ["data", "key", "on_drawn_change", "on_touch_change"]
    assert message["stage"] == build01(faces.screens[-1])["stage"]  # React가 못 그릴 때 보일 BUILD 01의 그림도 함께 간다
    assert at.radio(key="face_pick").value == "react" and side(at).startswith(SIDE[2])  # 브라우저의 답이 아직 없다

    # 브라우저가 알려 온 대로 적는다. 다른 화면을 두고 한 답은 이 화면의 답이 아니다
    answer = {"v": view.VERSION, "sig": message["sig"], "by": "react", "why": [], "font": "ok"}
    new.drawn = {**answer, "sig": "다른 화면"}
    at.run()
    assert side(at).startswith(SIDE[2])
    new.drawn = answer
    at.run()
    assert side(at).startswith(SIDE[1]) and "자리는 아직 재지 않았습니다" in side(at)
    new.drawn = {**answer, "by": "build01", "why": ["over:area", "content:7"]}  # 그리지 못해 BUILD 01의 그림으로 바꿨다
    at.run()
    assert side(at).startswith(SIDE[0]) and "부품이 제자리를 넘침(`over:area`)" in side(at)
    assert "보낸 것과 다름(`content:7`)" in side(at)
    assert old.calls == [] and len(new.calls) == 4 and not at.exception

    # view를 만들다가 무엇이 틀어지든 오류 창을 띄우지 않는다. 그 화면은 BUILD 01이 예전 그대로 그린다
    real = view.of
    for error, said in ((view.ViewDrift("시험으로 낸 어긋남"), "시험으로 낸 어긋남"), (KeyError("없는 칸"), "KeyError")):
        def broken(screen, error=error):
            raise error

        monkeypatch.setattr(view, "of", broken)
        before = len(old.calls)
        at.run()
        assert not at.exception and sent(at).component_name == "robot_face"
        assert len(new.calls) == 4 and len(old.calls) == before + 1 and old.calls[-1]["data"] == build01(faces.screens[-1])
        assert side(at).startswith(SIDE[0]) and "React는 이 화면을 그리지 못했습니다" in side(at) and said in side(at)
        assert said in at.session_state["face_why"]

    # 다시 만들 수 있게 되면 React에 다시 맡기고, 적어 둔 까닭은 지운다
    monkeypatch.setattr(view, "of", real)
    new.drawn = None
    at.run()
    assert not at.exception and len(new.calls) == 5 and len(old.calls) == 2
    assert "face_why" not in at.session_state and side(at).startswith(SIDE[2])


def test_the_same_screen_gives_the_same_message(menu, app, faces):
    """같은 화면이면 React에 보내는 것이 글자 하나까지 같다. 그래야 1초마다 다시 보내도 React가 다시 그리지 않는다."""

    def text(message: dict) -> str:
        return json.dumps(message, ensure_ascii=False)  # 보내는 것은 JSON 글이 되어 간다. 칸의 차례까지 같아야 같은 글이다

    table = Table(menu)
    table.start()
    first, again = view.data(table.screen()), view.data(table.screen())
    assert first == again and text(first) == text(again)
    assert sorted(first) == ["icons", "sig", "stage", "view"]  # 시각도, 번호도 들어 있지 않다
    table.touch("page:1")
    other = view.data(table.screen())
    assert other["view"]["page"] == 1 and other["sig"] != first["sig"]  # 화면이 다르면 sig가 다르다

    # 얼굴 화면도 받은 그대로 넘긴다. 가만히 둔 화면을 다시 그리면 React의 부품이 받는 것이 같다
    at = app.from_file(APP, default_timeout=60)
    at.session_state["face_want"] = "react"
    at.run()
    at.run()
    one, two = faces.new.calls
    assert not at.exception and one["data"] == two["data"] == view.data(faces.screens[-1])
    assert text(one["data"]) == text(two["data"]) and one["key"] == two["key"] == "robot_face_react"
    at.button(key="call2").click().run()  # 테이블이 로봇을 부르면 화면이 바뀌고, 그때는 sig도 바뀐다
    at.run()
    three = faces.new.calls[-1]
    assert not at.exception and len(faces.new.calls) == 3
    assert three["data"] == view.data(faces.screens[-1]) and three["data"]["sig"] != one["data"]["sig"]


def test_the_strings_given_to_streamlit_begin_with_a_comment_line(app, faces, tmp_path, monkeypatch):
    """Streamlit은 줄바꿈이 없는 CSS와 JS를 파일의 길로 읽는다. 그래서 설명 한 줄을 앞에 붙여 넘긴다. 빌드한 것은 UTF-8로 읽는다."""
    face = faces.face
    js = 'export default function (c) { c.parentElement.querySelector(".wrap").title = "얼굴" }'
    style = ".stage2>*{min-width:0}/* 자리 */"
    assert "\n" not in js + style  # 빌드한 것이 한 줄뿐이어도 된다
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "face.js").write_bytes(js.encode("utf-8"))
    (dist / "face.css").write_bytes(style.encode("utf-8"))
    mark = {"v": view.VERSION, "js": hashlib.sha256(js.encode("utf-8")).hexdigest(),
            "css": hashlib.sha256(style.encode("utf-8")).hexdigest(), "tests": 1}
    (dist / "stamp.json").write_text(json.dumps(mark), encoding="utf-8")
    monkeypatch.setattr(view, "FACE", tmp_path)
    monkeypatch.setattr(view, "DIST", dist)
    bundle = view.bundle()
    assert bundle == view.Bundle(js, style, mark)  # 한글이 깨지지 않았다

    css, code = face._texts(bundle)
    assert face.PREFIX.startswith("/*") and face.PREFIX.endswith("*/\n") and face.PREFIX.count("\n") == 1
    assert code == face.PREFIX + js
    assert css == face.PREFIX + piece_css() + "\n" + view.css() + "\n" + style  # BUILD 01의 꾸밈, 색과 모양, 자리. 이 차례로
    assert face._react(None) is None and (face.BUNDLE is None) == (face._react(face.BUNDLE) is None)

    # Streamlit이 그 글을 받아 주고, 브라우저로 그대로 실어 보낸다. React의 무대는 face2 안에 선다
    monkeypatch.setattr(face, "FACE2", face._react(bundle))
    at = app.from_file(APP, default_timeout=60)
    at.session_state["face_want"] = "react"
    at.run()
    assert not at.exception and sent(at).component_name == "robot_face_react"
    assert (sent(at).css_content, sent(at).js_content) == (css, code)
    assert sent(at).html_content == '<div class="wrap face2"></div>'


def test_a_touch_on_the_react_face_goes_to_the_floor_and_react_keeps_drawing(app, faces):
    """React가 그린 화면에서도 누른 곳은 그대로 홀로 간다. 화면이 바뀌어도 고른 쪽은 그대로다."""
    from views.hall import hall as opened

    old, new = faces.old, faces.new
    at = app.from_file(APP, default_timeout=60).run()
    h = opened()  # 얼굴 화면이 쓰는 바로 그 홀
    with h.lock:  # 로봇을 1번 테이블 앞에 세운다
        h.floor.robot.travel = 3600
        h.floor.call(1)
        h.floor.tick()
        h.floor.robot._arrive_at = 0
        h.floor.tick()
        assert h.floor.at == 1

    new.touches.append({"act": "page:1", "at": 7})
    at.radio(key="face_pick").set_value("react").run()  # 이 조각만 다시 그린다. 브라우저에서 화면을 누를 때처럼
    assert not at.exception
    pressed, after = new.calls  # 누른 것을 받으며 한 번, 바뀐 화면을 그리며 한 번
    assert (pressed["data"]["view"]["screen"], pressed["data"]["view"]["page"]) == ("menu_list", 0)
    assert after["data"]["view"]["page"] == 1 and after["data"] == view.data(faces.screens[-1])
    assert h.floor.screen().page == 1  # 홀이 쪽을 넘겼다
    assert at.session_state["last_touch"] == 7 and at.session_state["face_want"] == "react"
    assert at.radio(key="face_pick").value == "react" and len(old.calls) == 1 and side(at).startswith(SIDE[2])
    assert sent(at).component_name == "robot_face_react"


def test_react_is_switched_off_when_the_browser_does_not_answer(app, faces):
    """React에 맡긴 화면을 그렸다는 답이 3초 동안 없으면 이 창에서는 React를 끄고 BUILD 01로 그린다. 다시 고르면 다시 맡긴다."""
    from views.hall import hall as opened

    face, old, new, clock = faces.face, faces.old, faces.new, faces.clock
    at = app.from_file(APP, default_timeout=60)
    at.session_state["face_want"] = "react"
    at.run()
    assert side(at).startswith(SIDE[2]) and len(new.calls) == 1
    clock[0] += face.WAIT - 0.1
    at.run()
    assert len(new.calls) == 2 and old.calls == []  # 아직은 기다린다
    clock[0] += 0.1
    at.run()
    assert not at.exception and len(new.calls) == 2 and len(old.calls) == 1  # 이번에는 BUILD 01만 불렀다
    assert old.calls[0]["data"] == build01(faces.screens[-1]) and sent(at).component_name == "robot_face"
    assert side(at).startswith(SIDE[0]) and "3초 안에 답하지 않았습니다" in side(at) and "React를 껐습니다" in side(at)
    clock[0] += 60
    at.run()
    assert len(new.calls) == 2 and len(old.calls) == 2  # 꺼진 채로 있다
    at.radio(key="face_pick").set_value("build01").run()
    assert "face_off" not in at.session_state and "검사기가 본 그림" in side(at)
    at.radio(key="face_pick").set_value("react").run()
    assert not at.exception and len(new.calls) == 3 and side(at).startswith(SIDE[2])  # 다시 고르면 다시 맡긴다

    # 답이 오면 기다리기를 그친다. 화면이 바뀌면 새 화면의 답을 다시 기다린다. 앞 화면의 답은 새 화면의 답이 아니다
    idle = new.calls[-1]["data"]["sig"]
    new.drawn = {"v": view.VERSION, "sig": idle, "by": "react", "why": [], "font": "ok"}
    clock[0] += face.WAIT - 0.1
    at.run()
    assert side(at).startswith(SIDE[1]) and "face_wait" not in at.session_state
    clock[0] += 60
    at.run()
    assert side(at).startswith(SIDE[1]) and len(old.calls) == 3  # 답을 들은 화면은 오래 두어도 React가 그린다
    h = opened()
    with h.lock:  # 로봇이 2번 테이블로 떠나서 화면이 바뀐다
        h.floor.robot.travel = 3600
        h.floor.call(2)
        h.floor.tick()
    at.run()
    moving = new.calls[-1]["data"]["sig"]
    assert moving != idle and side(at).startswith(SIDE[2]) and at.session_state["face_wait"] == clock[0]
    clock[0] += face.WAIT - 0.1
    new.drawn = {**new.drawn, "sig": moving}
    at.run()
    assert side(at).startswith(SIDE[1]) and "face_wait" not in at.session_state

    # 기다린 시간은 화면이 또 바뀌어도 이어서 잰다. 어느 화면의 답도 오지 않은 채로 3초가 지나면 끈다
    with h.lock:  # 도착했다가 바로 떠나서, 쉬는 화면으로 돌아온다
        h.floor.robot._arrive_at = 0
        h.floor.tick()
        assert h.floor.leave()
    at.run()
    assert new.calls[-1]["data"]["sig"] == idle and side(at).startswith(SIDE[2])  # 남아 있는 것은 앞 화면의 답이다
    clock[0] += face.WAIT - 1
    with h.lock:  # 3번 테이블로 떠나서 화면이 또 바뀐다
        h.floor.call(3)
        h.floor.tick()
    at.run()
    assert new.calls[-1]["data"]["sig"] not in (idle, moving) and side(at).startswith(SIDE[2])
    clock[0] += 1
    at.run()
    assert not at.exception and len(old.calls) == 4 and sent(at).component_name == "robot_face"
    assert side(at).startswith(SIDE[0]) and "3초 안에 답하지 않았습니다" in side(at)
