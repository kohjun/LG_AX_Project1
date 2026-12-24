"""로봇 얼굴 미리보기와 가게 주인 화면. 지금까지 만든 것을 모두 이어서 브라우저에서 돌려 본다.

    uv run streamlit run app.py

- 로봇 얼굴: 테이블에서 로봇을 부르고, 화면을 누르고, 말을 적어 주문하고, 가상으로 결제한다.
- 가게 주인: 메뉴의 값과 품절을 고치고, 기본 화면 검사 보고서와 알림, 기록을 본다.

데이터베이스, AI 키(EXAONE_API_KEY), n8n 주소(ORDER_ROBOT_WEBHOOK)가 없어도 돈다. 없는 것은 왼쪽에 적힌다.
"""

import streamlit as st

from views import face, owner
from views.hall import hall

st.set_page_config(page_title="주문 로봇 화면", page_icon=":material/smart_toy:", layout="wide")

page = st.navigation([
    st.Page(face.page, title="로봇 얼굴", icon=":material/smart_toy:", url_path="face", default=True),
    st.Page(owner.page, title="가게 주인", icon=":material/storefront:", url_path="owner"),
])

with st.sidebar:
    h = hall()
    st.caption("이어진 것")
    st.markdown(
        f"- 데이터베이스: {'켜짐' if h.conn is not None else '꺼짐(기록을 남기지 않음)'}\n"
        f"- AI: {h.ai or '없음(아는 말만 알아들음)'}\n"
        f"- 알림: {'n8n으로 보냄' if h.notifier.url else '알림함에 바로 넣음'}"
    )

page.run()
