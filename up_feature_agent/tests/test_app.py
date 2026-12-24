"""화면(app.py)이 오류 없이 그려지는지 본다. 브라우저는 띄우지 않는다. 3D 세탁기와 휴대폰 화면 안쪽은 washer3d의 시험과 직접 눌러 보기로 확인한다."""

import json
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
from streamlit.components.v2.bidi_component.main import _make_trigger_id
from streamlit.testing.v1 import AppTest

from core.setup import Refused, read_setup
from maker.make import Look, Try
from maker.recorded import Recorded
from maker.shapes import Assumed
from screen.home import Home

APP = str(Path(__file__).parent.parent / "app.py")
PLAIN = "평일에는 소리를 끄고 주말에는 켜 줘. 그다음 헹굼 한 번, 800으로 6분 탈수하고 휴대폰으로 알려 줘."


@pytest.fixture
def page(tmp_path) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=120)
    at.session_state["home"] = Home(tmp_path, Recorded())  # 진짜 home 폴더와 AI를 건드리지 않는다
    return at.run()


def sent(page: AppTest, name: str) -> dict:
    """부품(washer3d, phone)이 이번 실행에서 받은 data."""
    return next(json.loads(part.proto.json) for part in page.get("bidi_component") if part.proto.component_name == name)


def tell(page: AppTest, name: str, event: dict) -> AppTest:
    """부품(washer3d, phone)이 알림 하나를 보낸 것처럼 화면을 다시 돌린다. 브라우저가 보내는 모양을 그대로 만든다."""
    part = next(part for part in page.get("bidi_component") if part.proto.component_name == name)
    states = page._tree.get_widget_states()
    trigger = states.widgets.add(id=_make_trigger_id(part.proto.id, "events"))
    trigger.json_trigger_value = json.dumps([{"event": "press" if name == "washer3d" else "act", "value": event}])
    return page._run(states)


def test_page_opens_and_follows_what_happens_at_home(page):
    assert not page.exception and not page.error
    assert [title.value for title in page.title] == ["말로 만드는 세탁기 기능"]
    assert [expander.label for expander in page.expander] == ["세탁기에 들어 있는 내 기능 0개와 지난 기록"]

    home = page.session_state["home"]
    home.say(PLAIN)
    home.say("넣어 줘")
    home.press("updated")
    page.run()
    assert not page.exception
    title = home.last.design.title
    assert [expander.label for expander in page.expander] == [f"방금 만든 기능의 속: {title}", "세탁기에 들어 있는 내 기능 1개와 지난 기록"]
    assert any("def feature(washer)" in code.value for code in page.code)

    page.select_slider[0].set_value(7).run()  # 가상 시각은 세탁을 시작하기 전이나 끝난 뒤에 바꿀 수 있다
    assert home.machine.hour == 7 and not page.exception
    home.press("start")
    page.run()
    assert page.select_slider[0].disabled and page.selectbox[0].disabled and page.slider[0].disabled  # 도는 중에는 못 바꾼다


def test_each_control_takes_every_change_in_a_row(page):
    """잇달아 바꿔도 하나도 버려지지 않고, 바꾼 그 실행에서 3D 세탁기도 새 값을 받는다. 요일은 3D 세탁기에 보내지 않는다."""
    machine = page.session_state["home"].machine
    for hour in (7, 9, 11, 13):
        page.select_slider[0].set_value(hour).run()
        assert (machine.hour, page.select_slider[0].value, sent(page, "washer3d")["hour"]) == (hour, hour, hour)
    for day in ("금", "토", "일", "월"):
        page.selectbox[0].set_value(day).run()
        assert (machine.weekday, page.selectbox[0].value) == (day, day)
    for load in (2.0, 6.0, 8.5, 10.0):
        page.slider[0].set_value(load).run()
        assert (machine.load_kg, page.slider[0].value, sent(page, "washer3d")["load_kg"]) == (load, load, load)
    assert not page.exception


def test_controls_show_what_the_machine_has(page):
    machine = page.session_state["home"].machine
    page.select_slider[0].set_value(7).run()
    machine.hour, machine.weekday, machine.load_kg = 5, "일", 9.5  # 화면에서 바꾸지 않았는데 세탁기의 값이 달라졌다
    page.run()
    assert (page.select_slider[0].value, page.selectbox[0].value, page.slider[0].value) == (5, "일", 9.5)
    page.select_slider[0].set_value(6).run()  # 그 뒤에 화면에서 바꾼 값도 그대로 들어간다
    assert (machine.hour, page.select_slider[0].value) == (6, 6)


def test_change_that_arrives_after_the_start_is_not_taken(page):
    home = page.session_state["home"]
    page.select_slider[0].set_value(7)  # 칸이 잠기기 전에 바꿨지만 아직 닿지 않았다
    home.press("power")
    home.press("start")  # 그 사이에 세탁이 시작됐다
    page.run()
    assert (home.machine.hour, home.machine.run.scene.hour) == (22, 22)
    assert page.select_slider[0].value == 22 and page.select_slider[0].disabled  # 칸은 세탁기의 값으로 돌아가 잠긴다


def test_what_the_ai_wrote_is_shown_as_written(page):
    """AI가 쓴 글과 검사 결과에 Markdown 기호가 있어도 기호로 읽지 않는다. 브라우저가 그린 모습까지는 여기서 보지 못한다."""
    home = page.session_state["home"]
    home.say(PLAIN)
    made = home.last
    design = made.design.model_copy(
        update={
            "title": "밤 10~7시 *조용히* __세게__ `a` [b](c) <b> &amp; :100: $1$ 역\\슬래시 두\n줄",
            "assumed": [Assumed(about="언제", what="조용히 하는 때", value="22~7시", why="보통 밤 10~7시는 조용해야 해요.")],
        }
    )
    refused = Try("", ("검사기가 막음. 2번째 줄: 허용하지 않은 함수: __import__",))
    looked = Look("언제", "*밤*은 22~7시", "상관없음", "<b>이미</b> 말함")
    home.last = replace(made, design=design, tries=(refused, *made.tries), looks=(looked,))
    page.run()
    assert not page.exception
    shown = [text.value for text in page.text]  # st.text는 Markdown도 HTML도 읽지 않는다
    assert "AI가 정한 것: 조용히 하는 때 = 22~7시 (보통 밤 10~7시는 조용해야 해요.)" in shown
    assert "한 번 더 살핀 것: *밤*은 22~7시 판단: 상관없음. <b>이미</b> 말함" in shown
    assert "1번째로 쓴 코드: 돌려보냄. 검사기가 막음. 2번째 줄: 허용하지 않은 함수: __import__" in shown
    assert "돌려 본 상황: 금요일은 소리 끄기 (통과)" in shown
    written = ("22~7시", "*밤*", "<b>이미</b>", "__import__")
    assert not any(word in mark.value for mark in (*page.markdown, *page.caption) for word in written)  # Markdown으로는 하나도 나가지 않는다
    # 제목은 Markdown으로만 그릴 수 있다. 한 줄로 모으고 기호마다 \를 붙여 내보낸다
    assert page.expander[0].label == r"방금 만든 기능의 속: 밤 10\~7시 \*조용히\* \_\_세게\_\_ \`a\` \[b](c) \<b> \&amp; \:100\: \$1\$ 역\\슬래시 두 줄"


def test_words_carry_the_number_of_what_the_screen_was_showing(page):
    """부품이 말에 실어 보낸 offer가 Home까지 간다. 화면에 뜨기 전의 제안을 승낙한 것으로 읽지 않는다."""
    home = page.session_state["home"]
    home.say(PLAIN)  # 제안이 생겼지만 화면은 아직 그리지 않았다
    assert sent(page, "phone")["offer"] is None and sent(page, "washer3d")["offer"] is None
    tell(page, "phone", {"id": "a", "name": "say", "text": "응", "via": "", "minute": None, "offer": None})
    assert not page.exception and home.offer is not None and home.status == "승인 대기"
    offer = sent(page, "phone")["offer"]  # 이제 화면이 제안을 보여 준다
    assert offer is not None and sent(page, "washer3d")["offer"] == offer
    tell(page, "washer3d", {"id": "b", "name": "say", "text": "응", "minute": None, "offer": "제안"})  # 숫자가 아니면 본 것이 없다고 여긴다
    assert home.offer is not None
    tell(page, "washer3d", {"id": "c", "name": "say", "text": "응", "minute": None, "offer": offer})
    assert not page.exception and home.status == "설치됨" and home.offer is None


def test_change_waits_until_home_is_done_with_what_it_was_doing(page):
    """조절 칸의 값은 Home이 하던 일을 마친 뒤에 옮긴다. 그 사이 세탁이 시작됐으면 받지 않는다."""
    home = page.session_state["home"]
    held = threading.Event()

    def start_slowly() -> None:
        with home.lock:
            held.set()
            time.sleep(0.5)
            home.press("power")
            home.press("start")

    other = threading.Thread(target=start_slowly)
    other.start()
    assert held.wait(30)
    page.select_slider[0].set_value(7).run()  # 다른 스레드가 Home을 쓰는 중에 값이 왔다
    other.join(30)
    assert not page.exception and (home.machine.hour, home.machine.run.scene.hour) == (22, 22)
    assert page.select_slider[0].value == 22 and page.select_slider[0].disabled


def test_page_still_opens_when_the_record_cannot_be_read(page):
    home = page.session_state["home"]
    home.say(PLAIN)
    home.say("넣어 줘")
    home.press("updated")
    page.run()
    (home.machine.home / "setup.json").write_text("{깨진 글", encoding="utf-8")
    with pytest.raises(Refused) as refused:
        read_setup(home.machine.home)
    page.run()
    assert not page.exception and not page.error  # 날것의 오류가 뜨지 않는다
    assert page.expander[-1].label == "세탁기에 들어 있는 내 기능 1개와 지난 기록"  # 마지막으로 읽은 모습
    assert sent(page, "phone")["seen"] == 1 and sent(page, "phone")["can_undo"]
    tell(page, "phone", {"id": "a", "name": "undo", "seen": 1})  # 되돌리려 하면 까닭을 대답으로 듣는다
    assert not page.exception and not page.error and home.messages[-1]["text"] == str(refused.value)


def test_korean_text_breaks_only_between_words(page):
    """소개 글과 조절 칸 위의 안내 글이 '넣/어요'처럼 낱말 가운데에서 끊기지 않게 한다. 브라우저가 그린 모습까지는 여기서 보지 못한다."""
    style = next(mark.value for mark in page.markdown if mark.value.startswith("<style>"))
    assert ".block-container .lead,.block-container [data-testid='stCaptionContainer'] p{word-break:keep-all}" in style
    assert [caption.value for caption in page.caption] == [
        "가상 세탁기의 지금 시각과 요일, 빨래 무게예요. 밤이나 주말로 바꾸면 만든 기능이 때에 맞게 도는지 볼 수 있어요. "
        "세탁을 시작하기 전이나 끝난 뒤에만 바꿀 수 있어요."
    ]


def test_page_carries_the_lg_logo_and_says_it_is_not_an_lg_service(page):
    """머리에 LG가 공개한 로고 파일을 그대로 싣고, 맨 아래에 LG의 공식 서비스가 아니라고 적는다."""
    marks = [mark.value for mark in page.markdown]
    logos = [mark for mark in marks if mark.startswith("<img class='brand'")]
    lead = next(mark for mark in marks if mark.startswith("<p class='lead'>"))
    assert len(logos) == 1 and "alt='LG'" in logos[0] and "src='data:image/png;base64," in logos[0]
    assert marks.index(logos[0]) < marks.index(lead)  # 로고는 제목과 소개 글 위에 온다
    assert marks[-1] == "<p class='unofficial'>개인 포트폴리오이며 LG전자의 공식 서비스가 아닙니다.</p>"


def test_page_opens_without_the_logo_file(tmp_path, monkeypatch):
    """로고 파일을 지워도 화면은 로고 없이 열린다."""
    real = Path.exists

    def exists(self, *args, **kwargs):
        return False if self.name == "lg_logo_on_light.png" else real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "exists", exists)
    at = AppTest.from_file(APP, default_timeout=120)
    at.session_state["home"] = Home(tmp_path, Recorded())
    at.run()
    assert not at.exception and not at.error
    assert not any(mark.value.startswith("<img class='brand'") for mark in at.markdown)
    assert at.markdown[-1].value.startswith("<p class='unofficial'>")


def test_page_does_not_fade_while_it_waits_for_the_ai(page):
    """AI의 답을 기다리는 동안 Streamlit이 온 화면을 흐리게 하지 않게 한다. 브라우저가 그린 모습까지는 여기서 보지 못한다."""
    style = next(mark.value for mark in page.markdown if mark.value.startswith("<style>"))
    assert "[data-testid='stElementContainer'][data-stale='true']{opacity:1!important}" in style
