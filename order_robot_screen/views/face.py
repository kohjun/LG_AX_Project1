"""로봇 얼굴 미리보기. 틀이 그린 화면을 그대로 보여 주고, 누른 곳을 홀에 넘긴다.

화면의 자리와 크기는 파이썬(틀)이 이미 정했다. 여기서는 그 화면을 창의 폭에 맞춰 줄여 놓기만 한다.
터치는 AI를 거치지 않는다. 누른 곳에 적힌 일(act)이 그대로 Floor.touch로 간다.

화면을 그리는 쪽은 둘이다. BUILD 01은 틀이 정한 자리에 그대로 놓는다. React(BUILD 02)는 같은 화면을 자리 없이 받아
브라우저가 자리를 잡는다. 그 자리는 아직 재 보지 않았으므로 기본은 BUILD 01이고, React는 빌드한 것(face/dist)이 있을 때
골라서 본다. React가 그리지 못하는 화면은 언제나 BUILD 01의 그림으로 보인다.
"""

from __future__ import annotations

import hashlib
import time

import streamlit as st

from core import view
from core.draw import piece, piece_css
from core.pay import APPROVED, DECLINED, TIMEOUT
from core.robot import IDLE, MOVING
from views.hall import TABLES, hall

JS = """
export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const wrap = parentElement.querySelector(".wrap");
  if (wrap.dataset.sig !== data.sig) {
    wrap.innerHTML = data.stage;
    wrap.dataset.sig = data.sig;
  }
  const stage = wrap.querySelector("#stage");
  const fit = () => {
    const k = wrap.clientWidth / data.width;
    stage.style.transform = "scale(" + k + ")";
    wrap.style.height = data.height * k + "px";
  };
  fit();
  const watcher = new ResizeObserver(fit);
  watcher.observe(wrap);
  const pressed = (event) => {
    const button = event.target.closest("button[data-act]");
    if (button) setTriggerValue("touch", { act: button.dataset.act, at: Date.now() });
  };
  wrap.addEventListener("click", pressed);
  return () => {
    watcher.disconnect();
    wrap.removeEventListener("click", pressed);
  };
}
"""

FACE = st.components.v2.component("robot_face", html='<div class="wrap"></div>', css=piece_css(), js=JS)

DRAW = "build01"  # 기본으로 그리는 쪽. 순서 2의 실측 검사를 통과하면 "react"로 바꾼다
SIDES = {"build01": "BUILD 01(검사한 그림)", "react": "React(BUILD 02, 자리는 아직 재지 않음)"}
PREFIX = "/* robot face */\n"  # 줄바꿈이 없는 글은 Streamlit이 파일 길로 읽는다. 그래서 첫 줄에 이것을 붙인다
WAIT = 3.0  # 초. React 화면이 이만큼 답이 없으면 이 창에서는 React를 끈다


def _texts(bundle: view.Bundle) -> tuple[str, str]:
    """Streamlit에 넘길 React 화면의 꾸밈(CSS)과 코드(JS). 둘 다 PREFIX로 시작한다.

    꾸밈에는 BUILD 01의 것도 넣는다. React가 그리지 못한 화면은 같은 자리에 BUILD 01의 무대를 넣어 보이기 때문이다.
    """
    return PREFIX + piece_css() + "\n" + view.css() + "\n" + bundle.css, PREFIX + bundle.js


def _react(bundle: view.Bundle | None):
    """React로 그리는 얼굴. 빌드한 것(face/dist)이 없으면 None."""
    if bundle is None:
        return None
    css, js = _texts(bundle)
    return st.components.v2.component("robot_face_react", html='<div class="wrap face2"></div>', css=css, js=js)


BUNDLE = view.bundle()  # 한 번만 읽는다. 다시 빌드했으면 이 프로그램을 다시 띄운다
FACE2 = _react(BUNDLE)

# 브라우저가 알려 오는 까닭(짧은 말)을 사람이 읽을 말로
REASONS = {
    "version": "React 묶음과 Python이 쓰는 view의 판이 다름",
    "content": "그린 것이 Python이 보낸 것과 다름",
    "font": "글꼴의 폭이 계산과 다름, Noto Sans KR 글꼴이 없으면 이렇게 됨",
    "error": "React가 그리다가 멈춤",
    "over:say": "건네는 말이 제자리를 넘침",
    "over:area": "부품이 제자리를 넘침",
    "over:pager": "쪽 넘기기가 제자리를 넘침",
    "over:bar": "잠긴 줄이 제자리를 넘침",
    "over:stage": "그린 것이 화면 밖으로 넘침",
    "over": "화면의 한 곳이 제자리를 넘침",
}

EVENTS = {
    "call": "로봇을 부름", "left": "로 떠남", "arrived": "에 도착", "done": "을 떠남", "staff_call": "직원 호출",
    "pay": "결제", "dropped": "찾기를 그만둠", "stuck": "떠나지 못함", "menu": "메뉴판을 바꿈", "not_saved": "기록하지 못함",
}
PAY_RESULTS = {APPROVED: "승인", DECLINED: "거절", TIMEOUT: "시간 초과"}


def page() -> None:
    h = hall()
    left, right = st.columns([7, 3], gap="large")
    with left:
        _screen(h)
        _say(h)
    with right:
        _floor(h)


@st.fragment(run_every=1.0)
def _screen(h) -> None:
    with h.lock:
        state = h.floor.tick()
        screen = h.floor.screen()
    drawn = piece(screen)
    data, told = _react_data(screen), None
    if data is None:
        sig = hashlib.md5(drawn["stage"].encode("utf-8")).hexdigest()
        result = FACE(data={**drawn, "sig": sig}, key="robot_face", on_touch_change=lambda: None)
    else:  # 한 번에 한쪽만 부른다. 화면이 같으면 data도 같아서, 1초마다 다시 보내도 React는 다시 그리지 않는다
        result = FACE2(data=data, key="robot_face_react", on_touch_change=lambda: None, on_drawn_change=lambda: None)
        told = _heard(data["sig"], result.drawn)
    touch = result.touch
    if touch and touch.get("at") != st.session_state.get("last_touch"):
        st.session_state["last_touch"] = touch["at"]  # 같은 터치를 두 번 받지 않는다
        with h.lock:
            h.floor.touch(str(touch.get("act", "")))
        st.rerun(scope="fragment")
    if state["busy"] is not None:
        st.caption(f"AI에게 묻는 중입니다. {state['busy']:.0f}초째. 손님의 말: “{state['asked']}”")
    elif screen.kind == "pay_wait":
        if st.button("카드나 휴대폰을 댄다(가상 결제)", type="primary", key="present"):
            with h.lock:
                h.floor.present()
            st.rerun(scope="fragment")
    elif state["at"] is None:
        st.caption("오른쪽에서 테이블을 골라 로봇을 부르면 주문이 시작됩니다.")
    else:
        st.caption(f"{state['at']}번 테이블 앞입니다. 화면을 누르거나 아래에 말을 적어 보세요.")
    _side(data is not None, told)


def _by() -> str:
    """이번에 화면을 그릴 쪽. React는 빌드한 것이 있고, 그쪽을 골랐고, 꺼 두지 않았을 때만."""
    state = st.session_state
    if FACE2 is not None and state.get("face_want", DRAW) == "react" and not state.get("face_off"):
        return "react"
    return "build01"


def _react_data(screen) -> dict | None:
    """React에 보낼 것. None이면 BUILD 01로 그린다. React를 고르지 않았을 때, 답이 없어 껐을 때, 보낼 것을 만들지 못했을 때다.

    view.data는 화면이 같으면 언제나 같은 것을 준다. 여기서 시각이나 번호를 더하면 React가 1초마다 다시 그린다.
    """
    state = st.session_state
    state.pop("face_why", None)
    data = None
    if _by() == "react":
        since = state.get("face_wait")
        if since is not None and _now() - since >= WAIT:
            state["face_off"] = f"React 화면이 {WAIT:.0f}초 안에 답하지 않았습니다"
        else:
            try:
                data = view.data(screen)
            except Exception as error:  # ViewDrift든 무엇이든. 여기는 1초마다 다시 그려지므로 오류 창을 띄우지 않는다
                if isinstance(error, view.ViewDrift):
                    state["face_why"] = _noted("틀이 놓은 것과 React에 보낼 것이 어긋났습니다", error)
                else:
                    state["face_why"] = _noted("React에 보낼 것을 만들다가 멈췄습니다", f"{type(error).__name__}: {error}")
    if data is None:  # React에 맡기지 않는 동안에는 기다린 시간을 재지 않는다
        state.pop("face_wait", None)
    return data


def _heard(sig: str, drawn) -> dict | None:
    """브라우저가 이 화면을 어떻게 그렸다고 알려 왔는가. 이 화면의 답이 아직 없으면 None이고, 그때부터 기다린 시간을 잰다.

    drawn은 브라우저가 마지막으로 알려 온 것이다. 화면이 바뀐 바로 뒤에는 앞 화면의 답이 남아 있으므로 sig로 가려낸다.
    기다린 시간은 화면이 또 바뀌어도 이어서 잰다. 이 화면의 답이 와야 그친다.
    """
    state = st.session_state
    if isinstance(drawn, dict) and drawn.get("sig") == sig:
        state.pop("face_wait", None)
        return drawn
    state.setdefault("face_wait", _now())
    return None


def _side(asked: bool, told: dict | None) -> None:
    """그리는 쪽을 고르는 곳과, 지금 화면을 어느 쪽이 왜 그렸는지 알리는 한 줄. asked는 이번에 React에 맡겼는가."""
    want = st.session_state.get("face_want", DRAW)
    shown = want if FACE2 is not None and want in SIDES else "build01"
    # 고른 것은 face_want에 따로 적어 둔다. 고르기(face_pick)의 값은 이 조각이 그려지지 않는 동안(다른 화면에 다녀올 때)
    # Streamlit이 지우기 때문이다. 펼치는 목록은 1초마다 다시 그릴 때 닫혀 버려서, 늘 펼쳐져 있는 고르기로 둔다
    st.radio("화면을 그리는 쪽", list(SIDES), index=list(SIDES).index(shown), format_func=SIDES.get, key="face_pick",
             horizontal=True, disabled=FACE2 is None, on_change=_picked)
    st.caption(_why(asked, told))


def _picked() -> None:
    """그리는 쪽을 골랐다. 꺼 둔 것과 적어 둔 것을 지우고 처음부터 다시 해 본다."""
    state = st.session_state
    state["face_want"] = state["face_pick"]
    for key in ("face_off", "face_why", "face_wait"):
        state.pop(key, None)


def _why(asked: bool, told: dict | None) -> str:
    """지금 화면을 어느 쪽이 그렸고 왜 그런지. told는 브라우저가 이 화면을 두고 알려 온 것."""
    state = st.session_state
    old = "BUILD 01이 그린 화면입니다. "
    if FACE2 is None:
        return (old + "빌드한 React 화면(face/dist)이 없거나 도장이 맞지 않아 React는 고를 수 없습니다. face 폴더에서 "
                "`npm run build`를 돌리고(처음이면 `npm install` 먼저) 이 프로그램을 다시 띄우면 고를 수 있습니다.")
    if asked and told is None:
        return f"React에 화면을 맡겼습니다. 그렸다는 답을 기다리는 중이고, {WAIT:.0f}초 안에 답이 없으면 BUILD 01로 그립니다."
    if asked and told.get("by") == "react":
        if told.get("font") == "unseen":
            seen = "그린 것은 Python이 보낸 것과 같습니다. 창이 보이지 않아 넘치는 곳과 글꼴의 폭은 아직 보지 못했습니다."
        else:
            seen = "그린 것은 Python이 보낸 것과 같고 넘치는 곳이 없습니다."
            seen += " 글꼴의 폭은 계산과 다릅니다." if told.get("font") == "off" else ""
        return f"React가 그린 화면입니다(BUILD 02). {seen} 자리는 아직 재지 않았습니다."
    if asked:
        codes = told.get("why")
        codes = codes if isinstance(codes, list) else [codes] if codes else []
        why = "까닭: " + ", ".join(_reason(code) for code in codes) + "." if codes else "까닭은 알려 오지 않았습니다."
        return old + f"React에 맡겼지만 이 화면은 그리지 못해 브라우저가 BUILD 01의 그림으로 바꿨습니다. {why}"
    if state.get("face_off"):
        return old + f"{state['face_off']}. 그래서 이 창에서는 React를 껐습니다. BUILD 01을 골랐다가 React를 다시 고르면 다시 맡깁니다."
    if state.get("face_why"):
        return old + f"React는 이 화면을 그리지 못했습니다. 까닭: {state['face_why']}."
    return old + "틀이 자리를 정하고 검사기가 본 그림입니다. 위에서 React를 고르면 같은 화면을 React가 그립니다."


def _reason(code: object) -> str:
    """브라우저가 알려 온 까닭 하나를 사람이 읽을 말로. 알려 온 말도 그대로 곁에 적는다."""
    name, _, rest = str(code).partition(":")
    words = REASONS.get(f"{name}:{rest}") or REASONS.get(name)
    return _noted(words, code) if words else _quote(code)


def _noted(words: str, detail: object) -> str:
    """말 뒤에, 바깥에서 온 글을 괄호에 넣어 붙인다."""
    quoted = _quote(detail)
    return f"{words}({quoted})" if quoted else words


def _quote(text: object) -> str:
    """바깥에서 온 글(오류의 말, 브라우저가 보낸 말)을 설명에 넣을 수 있게. 한 줄로 줄이고, 꾸밈 글자로 읽히지 않게 감싼다."""
    line = " ".join(str(text).split())[:200].replace("`", "'")
    return f"`{line}`" if line else ""


def _now() -> float:
    """흐르는 시간(초). 답을 기다린 시간을 잴 때 쓴다."""
    return time.monotonic()


def _say(h) -> None:
    with st.form("say", clear_on_submit=True, border=False):
        box, send = st.columns([6, 1], vertical_alignment="bottom")
        text = box.text_input("손님의 말", placeholder="예: 국물 있는 거 뭐 있어요? / 비빔밥 하나 주세요 / 글자가 너무 작아요")
        sent = send.form_submit_button("말하기", width="stretch")
    if sent and text.strip():
        with h.lock:
            at_table = h.floor.table is not None
            if at_table:
                h.floor.say(text)
        if not at_table:
            st.toast("로봇이 테이블 앞에 있을 때 말할 수 있습니다.")


@st.fragment(run_every=1.0)
def _floor(h) -> None:
    with h.lock:
        state = h.floor.state()
        events = list(h.floor.events[-6:])
        pay_next = h.pay_next
    robot = state["robot"]
    st.subheader("가상 식당")
    if robot["status"] == IDLE:
        where = "쉬는 중"
    elif robot["status"] == MOVING:
        where = f"{robot['table']}번 테이블로 가는 중({robot['eta']:.0f}초)"
    else:
        where = f"{robot['table']}번 테이블 앞"
    st.markdown(f"**로봇** {where}")
    if robot["queue"]:
        st.markdown("**기다리는 테이블** " + " → ".join(f"{n}번" for n in robot["queue"]))
    if state["quiet"] is not None:
        limit = h.floor.idle
        st.progress(min(state["quiet"] / limit, 1.0),
                    text=f"입력 없이 {state['quiet']:.0f}초. {limit:.0f}초가 되면 " + ("떠납니다" if state["nudged"] else "더 필요한지 묻습니다"))
    st.caption("로봇을 부르는 테이블")
    for number, column in zip(TABLES, st.columns(len(TABLES))):
        if column.button(f"{number}번", key=f"call{number}", width="stretch"):
            with h.lock:
                h.floor.call(number)
            st.rerun(scope="fragment")
    if st.button("지금 테이블 떠나기", key="leave", width="stretch", disabled=state["at"] is None):
        with h.lock:
            left = h.floor.leave()
        if not left:
            st.toast("이미 낸 돈이 있어 떠나지 못했습니다. 직원에게 알렸습니다.")
        st.rerun(scope="fragment")
    # 펼치는 목록은 1초마다 다시 그릴 때 닫혀 버려서, 늘 펼쳐져 있는 고르기로 둔다
    picked = st.radio("가상 결제 창구의 답", list(PAY_RESULTS), format_func=PAY_RESULTS.get,
                      index=list(PAY_RESULTS).index(pay_next), key="pay_next", horizontal=True)
    if picked != pay_next:
        h.set_pay_next(picked)
    st.caption("최근에 일어난 일")
    for event in reversed(events):
        table = f"{event['table']}번 테이블" if event["table"] is not None else ""
        note = f" ({event['note']})" if event["note"] else ""
        st.markdown(f"<small>{event['at']} {table} {EVENTS.get(event['kind'], event['kind'])}{note}</small>", unsafe_allow_html=True)
