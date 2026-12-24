"""가게 주인 화면. 메뉴의 값과 품절을 고치고, 기본 화면 검사 보고서, 알림, 기록을 본다.

값을 바꾸는 곳은 메뉴판 하나뿐이다. 화면과 계산은 모두 그 메뉴판을 읽으므로, 여기서 고치면 둘이 함께 바뀐다.
메뉴가 바뀌면 기본 화면을 다시 만들어 검사하고 결과를 알린다(n8n이 켜져 있으면 n8n이, 아니면 이 프로그램이).
"""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from core.money import won
from core.notify import KINDS
from views.hall import MenuError, hall

VIA = {"n8n": "n8n", "direct": "바로 넣음", "sending": "보내는 중"}


def page() -> None:
    h = hall()
    menu_tab, check_tab, alert_tab, record_tab = st.tabs(["메뉴", "검사 보고서", "알림", "기록"])
    with menu_tab:
        _menu(h)
    with check_tab:
        _check(h)
    with alert_tab:
        _alerts(h)
    with record_tab:
        _records(h)


def _menu(h) -> None:
    with h.lock:
        menu = h.menu
        rows = [
            {"번호": item.id, "이름": item.name_ko, "분류": menu.categories[item.category]["ko"], "값(원)": item.price,
             "품절": item.sold_out}
            for item in menu.items()
        ]
        serving = h.floor.at
    st.caption("값과 품절만 고칠 수 있습니다. 고친 것은 다음 손님부터 쓰입니다." + ("" if h.conn is not None else
               " 데이터베이스가 꺼져 있어, 프로그램을 끄면 고친 것이 사라집니다."))
    edited = st.data_editor(
        rows, hide_index=True, width="stretch", key="menu_editor", disabled=["번호", "이름", "분류"],
        column_config={"값(원)": st.column_config.NumberColumn(min_value=0, step=100, format="%d")},
    )
    changes = {}
    for before, after in zip(rows, edited):
        change = {}
        if after["값(원)"] != before["값(원)"] and after["값(원)"] is not None:
            change["price"] = int(after["값(원)"])
        if bool(after["품절"]) != before["품절"]:
            change["sold_out"] = bool(after["품절"])
        if change:
            changes[before["번호"]] = change
    if st.button(f"바꾼 {len(changes)}가지 적용" if changes else "바꾼 것이 없습니다", type="primary", disabled=not changes):
        try:
            told = h.change_menu(changes)
        except MenuError as error:
            st.error(f"고치지 못했습니다: {error}")
        else:
            st.session_state.pop("menu_editor", None)
            st.session_state["menu_told"] = told + (
                [f"지금 {serving}번 테이블의 손님이 끝난 뒤에 바뀝니다."] if serving is not None else [])
            st.rerun()
    if st.session_state.get("menu_told"):
        st.success("방금 바꾼 것: " + " / ".join(st.session_state["menu_told"]) + " 검사 결과는 '알림'에 옵니다.")


def _check(h) -> None:
    st.caption("기본 화면은 AI가 실패했을 때 물러날 자리입니다. 지금 메뉴판으로 모두 그려서 기준 8가지로 잽니다.")
    if st.button("지금 검사하기") or "check_result" not in st.session_state:
        with st.spinner("기본 화면을 그려서 재는 중입니다"):
            st.session_state["check_result"] = h.check()
    result = st.session_state["check_result"]
    done, pages, failed = st.columns(3)
    done.metric("검사한 상황", f"{result['checked']}가지")
    pages.metric("쪽", f"{result['pages']}쪽")
    failed.metric("탈락", f"{result['failed_count']}가지")
    (st.success if result["pass"] else st.error)(result["text"])
    only_failed = st.toggle("탈락한 것만 보기", value=not result["pass"])
    rows = [
        {"화면": row["screen"], "언어": row["lang"], "쪽": row["pages"], "결과": "통과" if row["pass"] else "탈락",
         "까닭": "; ".join(f"{fail['id']} {fail['where']}: {fail['got']}" for fail in row["fails"][:3])}
        for row in result["rows"] if not only_failed or not row["pass"]
    ]
    st.dataframe(rows, hide_index=True, width="stretch")


@st.fragment(run_every=3.0)
def _alerts(h) -> None:
    rows = h.alerts(60)
    st.caption("직원 호출, 결제 결과, 메뉴가 바뀐 뒤의 검사 결과가 여기로 옵니다. "
               + ("n8n을 거쳐 옵니다." if h.notifier.url else "n8n 주소가 없어 프로그램이 바로 넣습니다."))
    if not rows:
        st.info("아직 알림이 없습니다.")
        return
    st.dataframe(
        [{"때": _when(row["at"]), "일": KINDS.get(row["kind"], row["kind"]),
          "테이블": f"{row['table_no']}번" if row["table_no"] is not None else "", "내용": row["text"], "온 길": VIA.get(row["via"], row["via"])} for row in rows],
        hide_index=True, width="stretch",
    )


def _records(h) -> None:
    orders = h._db(lambda db, conn: db.orders(conn, 30))
    screens = h._db(lambda db, conn: db.screens(conn, 40))
    scores = h._db(lambda db, conn: db.scores(conn, None, 10))
    with h.lock:
        unheard = list(h.floor.unheard)
    st.subheader("주문")
    if orders is None:
        st.info("데이터베이스가 꺼져 있어 기록이 없습니다. 'docker compose up -d'로 켭니다.")
    elif not orders:
        st.info("아직 끝난 주문이 없습니다.")
    else:
        st.dataframe(
            [{"번호": row["id"], "때": _when(row["updated_at"]), "테이블": row["table_no"], "상태": row["status"],
              "담은 것": row["lines"], "합계": won(row["total"]), "받은 돈": won(row["paid"])} for row in orders],
            hide_index=True, width="stretch",
        )
    st.subheader("손님에게 보인 화면")
    if screens:
        st.dataframe(
            [{"번호": row["id"], "때": _when(row["at"]), "테이블": row["table_no"], "화면": row["screen"],
              "건넨 말": row["spec"].get("say") or "", "검사": "통과" if row["passed"] else "탈락"} for row in screens],
            hide_index=True, width="stretch",
        )
    else:
        st.info("아직 기록이 없습니다.")
    st.subheader("채점 점수")
    if scores:
        st.dataframe(
            [{"번호": row["id"], "때": _when(row["at"]), "묶음": row["set_name"], "답한 것": row["maker"],
              "점수": f"{row['done']}/{row['total']}", "판정": {True: "합격", False: "불합격", None: "-"}[row["passed"]]}
             for row in scores],
            hide_index=True, width="stretch",
        )
    else:
        st.info("적힌 점수가 없습니다.")
    st.subheader("알아듣지 못한 말")
    st.caption("아는 말을 넓힐 때 쓰려고 모읍니다. 누가 한 말인지는 남기지 않고, 프로그램을 끄면 사라집니다.")
    if unheard:
        st.dataframe([{"말": each["text"], "까닭": each["why"]} for each in unheard], hide_index=True, width="stretch")
        if st.button("모아서 알림으로 보내기"):
            st.success(f"{h.send_unheard()}개를 보냈습니다.")
    else:
        st.info("아직 없습니다.")


def _when(value) -> str:
    """이 컴퓨터의 시각으로."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    return f"{value.astimezone():%m-%d %H:%M:%S}"
