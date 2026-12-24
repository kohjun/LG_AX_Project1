"""화면. 왼쪽에 3D 세탁기, 오른쪽에 휴대폰.

  uv run streamlit run app.py

세탁기의 버튼과 마이크, 휴대폰의 채팅과 마이크가 모두 screen.home.Home 하나로 모인다.
이 파일은 그 둘을 그리고, 눌리거나 들은 것을 Home에 알려 주기만 한다.
"""

from __future__ import annotations

import base64
import os
import re
from pathlib import Path

import streamlit as st

from screen.home import PHONE_MIC, WASHER_MIC, Home, timetable
from screen.machine import DAYS_OF_WEEK
from store import installs, suggestions, usage
from store.journal import connected

ROOT = Path(__file__).parent
DIST = ROOT / "washer3d" / "dist"
LOGO = ROOT / "washer3d" / "assets" / "lg_logo_on_light.png"  # LG가 공개한 공식 로고(흰 바탕용). 고치지 않고 쓴다. 없으면 로고 없이 그린다
HEIGHT = 680
MARKS = re.compile(r"[\\`*_~\[<&:$]")  # Markdown과 Streamlit이 기호로 읽는 글자
LINKS = re.compile(r"(?i)www(?=\.)|https?(?=\\:)|(?=@)")  # 주소로 읽혀 링크가 되는 자리. \로는 막지 못한다


@st.cache_data(show_spinner=False)
def asset(name: str, changed: float) -> str:
    """묶어 둔 화면 코드. changed(고친 시각)가 달라지면 다시 읽는다."""
    return (DIST / name).read_text(encoding="utf-8")


@st.cache_data(show_spinner=False)
def logo(changed: float) -> str:
    """페이지 머리에 넣을 로고 그림. changed(고친 시각)가 달라지면 다시 읽는다."""
    return base64.b64encode(LOGO.read_bytes()).decode("ascii")


def part(name: str, mark: str):
    files = {kind: DIST / f"{name}.{kind}" for kind in ("js", "css")}
    return st.components.v2.component(
        name,
        html=f"<div {mark}></div>",
        css=asset(files["css"].name, files["css"].stat().st_mtime),
        js=asset(files["js"].name, files["js"].stat().st_mtime),
    )


def home() -> Home:
    if "home" not in st.session_state:
        folder = Path(os.environ.get("UP_HOME") or ROOT / "home")
        who = st.query_params.get("who", "")  # 주소 끝에 ?who=엄마 처럼 붙이면 누가 넣고 되돌렸는지 기록에 남는다
        washer = folder / "washer"
        st.session_state.home = Home(
            folder, journal=connected(), book=installs.connected(washer), who=who, usage=usage.connected(washer), ideas=suggestions.connected(washer)
        )
    return st.session_state.home


def number(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def handle(where: str, event: object) -> bool:
    """화면이 알려 온 것 하나를 한 번만 처리한다. 브라우저에서 온 값이므로 모양을 확인하고 쓴다."""
    if not isinstance(event, dict) or not isinstance(event.get("name"), str):
        return False
    if st.session_state.get(f"handled {where}") == event.get("id"):
        return False
    st.session_state[f"handled {where}"] = event.get("id")
    name, minute, text = event["name"], number(event.get("minute")), event.get("text")
    if name == "say":
        via = WASHER_MIC if where == "washer" else PHONE_MIC if event.get("via") == PHONE_MIC else ""
        # offer: 그 말을 할 때 화면에 떠 있던 물음이나 제안의 번호. 없었으면 None이고, Home은 그 뒤에 생긴 것의 대답으로 치지 않는다
        home().say(text if isinstance(text, str) else "", via, minute, number(event.get("offer")))
    elif where == "washer":
        home().press(name, minute)
    else:
        home().act(name, number(event.get("seen")))
    return True


def told(where: str, trigger: str):
    """부품이 무언가 알리면 화면을 다시 그리기 전에 먼저 처리한다."""

    def callback() -> None:
        state = st.session_state.get(where)
        handle(where, state.get(trigger) if hasattr(state, "get") else None)

    return callback


def moved(name: str):
    """조절 칸의 값이 바뀌면 화면을 다시 그리기 전에 가상 세탁기에 옮긴다. 그래야 같은 실행에서 3D 세탁기도 새 값을 받는다."""

    def callback() -> None:
        one = home()
        with one.lock:  # Home이 다른 알림을 처리하는 중이면 끝난 뒤에 옮긴다
            if not one.machine.busy():  # callback은 칸이 잠기기 전에 돈다. 잠기기 직전에 바꾼 값이 세탁이 시작된 뒤에 닿으면 받지 않는다
                setattr(one.machine, name, st.session_state[name])

    return callback


def show(key: str, value: object) -> None:
    """조절 칸이 가상 세탁기의 값을 보여 주게 한다. 처음 그릴 때와, 세탁기의 값이 칸이 아는 것과 달라졌을 때만 고쳐 쓴다."""
    if st.session_state.get(key) != value:
        st.session_state[key] = value


def plain(text: str) -> str:
    """AI가 쓴 글을 expander 제목처럼 Markdown으로만 그려지는 자리에 넣을 때 쓴다. 한 줄로 모으고 기호 앞에 \\를 붙여 적힌 그대로 보이게 한다.

    주소처럼 보이는 글은 보이지 않는 글자(U+2060)를 끼워 링크가 되지 않게 한다. ' -> '나 ' -- '가 화살표와 줄표로 바뀌는 것은 막지 못한다.
    """
    escaped = MARKS.sub(r"\\\g<0>", " ".join(text.split()))
    return LINKS.sub(lambda found: found.group(0) + "\u2060", escaped)


st.set_page_config(page_title="말로 만드는 세탁기 기능", layout="wide")
st.markdown(
    "<style>.block-container{padding-top:1.6rem;padding-bottom:2rem;max-width:1320px}"
    "h1{font-size:1.875rem!important;line-height:1.25!important;font-weight:800!important;letter-spacing:-.02em;padding-bottom:.15rem!important}"
    ".block-container .lead{font-size:1.0625rem;line-height:1.6;color:#5E5750;margin:0 0 1rem;max-width:46rem}"
    # 우리말은 띄어 쓴 곳에서만 줄을 바꾼다. 그냥 두면 '넣/어요'처럼 낱말 가운데에서 끊긴다
    ".block-container .lead,.block-container [data-testid='stCaptionContainer'] p{word-break:keep-all}"
    # 로고 그림은 둘레에 빈 자리를 품고 있다. 그만큼 왼쪽과 위로 당겨 로고의 왼쪽 끝을 제목의 왼쪽 끝에 맞춘다
    ".block-container .brand{display:block;height:3.5rem;width:auto;margin:-.58rem 0 -1rem -.58rem}"
    ".block-container .unofficial{font-size:.8125rem;line-height:1.5;color:#5E5750;margin:1.25rem 0 0;word-break:keep-all}"
    # 조절 막대의 빈 부분은 흰 바탕에서 거의 보이지 않는다. 가는 테를 둘러 어디까지 움직일 수 있는지 보이게 한다
    "[data-testid='stSlider'] [role='group']>div>div:first-child{box-shadow:0 0 0 1px #817869}"
    # 다시 그리는 동안 Streamlit은 앞의 화면을 흐리게 한다. AI의 답을 기다리는 내내 온 화면이 흐려지므로 끈다. 기다린다는 표시는 휴대폰과 세탁기가 한다
    "[data-testid='stElementContainer'][data-stale='true']{opacity:1!important}"
    "header[data-testid='stHeader']{background:transparent}</style>",
    unsafe_allow_html=True,
)
if not (DIST / "washer3d.js").exists() or not (DIST / "phone.js").exists():
    st.error("화면 코드가 아직 묶이지 않았습니다. washer3d 폴더에서 `npm install`과 `npm run build`를 한 번 실행해 주세요.")
    st.stop()

one = home()
if LOGO.exists():
    st.markdown(f"<img class='brand' alt='LG' src='data:image/png;base64,{logo(LOGO.stat().st_mtime)}'>", unsafe_allow_html=True)
st.title("말로 만드는 세탁기 기능")
st.markdown(
    "<p class='lead'>원하는 세탁을 말하면 AI가 새 기능을 만들어요. 가상 세탁기에서 먼저 돌려 보고, 허락한 것만 세탁기에 넣어요.</p>",
    unsafe_allow_html=True,
)

view = one.view()
left, right = st.columns([1.72, 1], gap="medium")
with left:
    washer = part("washer3d", "data-washer")(
        key="washer", data={**view["washer"], "height": HEIGHT}, height=HEIGHT, on_press_change=told("washer", "press")
    )
with right:
    phone = part("phone", "data-phone")(
        key="phone", data={**view["phone"], "height": HEIGHT}, height=HEIGHT, on_act_change=told("phone", "act")
    )
if handle("washer", washer.press) | handle("phone", phone.act):  # 위의 callback이 놓친 것이 있으면 여기서 처리하고 다시 그린다
    st.rerun()

with one.lock:  # Home이 다른 알림을 처리하는 중이면 끝난 뒤의 모습을 읽는다
    machine = one.machine
    hour, weekday, load_kg, busy = machine.hour, machine.weekday, float(machine.load_kg), machine.busy()
    made, trail, setup = one.last, list(one.trail), one.setup  # setup은 방금 view()가 읽은 기록. 읽지 못했으면 마지막으로 읽은 모습
with left:
    st.caption(
        "가상 세탁기의 지금 시각과 요일, 빨래 무게예요. 밤이나 주말로 바꾸면 만든 기능이 때에 맞게 도는지 볼 수 있어요. "
        "세탁을 시작하기 전이나 끝난 뒤에만 바꿀 수 있어요."
    )
    show("hour", hour)
    show("weekday", weekday)
    show("load_kg", load_kg)
    when, day, load = st.columns(3)
    # 값은 key와 on_change로 옮긴다. 가상 세탁기의 값을 기본값으로 넘기면 값이 바뀔 때마다 위젯이 새것으로 바뀌어 잇달아 바꾼 값이 버려진다
    when.select_slider("지금 시각", range(24), key="hour", format_func=lambda hour: f"{hour}시", on_change=moved("hour"), disabled=busy)
    day.selectbox("요일", DAYS_OF_WEEK, key="weekday", on_change=moved("weekday"), disabled=busy)
    load.slider("빨래 무게", 1.0, 12.0, step=0.5, format="%.1fkg", key="load_kg", on_change=moved("load_kg"), disabled=busy)

if made is not None:
    # AI가 쓴 글과 검사 결과는 Markdown으로 읽히지 않게 st.text로 보여 준다. "10~7시"나 "__import__"가 적힌 그대로 보여야 한다
    with st.expander(f"방금 만든 기능의 속: {plain(made.design.title)}"):
        if trail:
            st.text("지나온 단계: " + ", ".join(trail))
        for value in made.design.assumed:
            st.text(f"AI가 정한 것: {value.what} = {value.value} ({value.why})")
        for look in made.looks:
            st.text(f"한 번 더 살핀 것: {look.fact} 판단: {look.verdict}. {look.why}")
        for count, old in enumerate(made.tries, 1):
            st.text(f"{count}번째로 쓴 코드: " + ("검사와 시험을 통과" if not old.problems else "돌려보냄. " + old.problems[0]))
        if made.code:
            st.code(made.code, language="python")
        for result in made.results:
            st.text(f"돌려 본 상황: {result.title} ({'통과' if result.ok else '통과하지 못함'})")
            st.dataframe([{"시각": at, "한 일": did} for at, did in timetable(result.washer)], hide_index=True, width="stretch")

with st.expander(f"세탁기에 들어 있는 내 기능 {len(setup.features)}개와 지난 기록"):
    st.dataframe(
        [{"번호": old.number, "한 일": old.why, "그때 들어 있던 기능": ", ".join(feature.title for feature in old.features) or "없음"} for old in reversed(setup.history)],
        hide_index=True,
        width="stretch",
    )

st.markdown("<p class='unofficial'>개인 포트폴리오이며 LG전자의 공식 서비스가 아닙니다.</p>", unsafe_allow_html=True)
