"""모범 답안. 채점 문제의 말마다 '이렇게 하면 맞다'를 화면 제작의 도구로 적어 둔 것이다.

쓰임은 둘뿐이다.
  1. 문제가 지금의 도구와 화면으로 풀리는지 본다. 모범 답안으로도 안 풀리면 문제가 틀린 것이다.
  2. 채점기가 맞는 답에는 점수를 주고 틀린 답에는 주지 않는지 본다.

화면 제작(maker/)은 이 파일을 읽으면 안 된다. 본 채점 문제의 답을 보고 지시문을 다듬으면 점수가 뜻을 잃는다.
여기 없는 말을 들으면 KeyError가 나고, 테이블은 되묻는 기본 화면으로 물러난다.
"""

from __future__ import annotations

from core.table import Tools


def maker(tools: Tools, text: str) -> None:
    ANSWERS[text](tools)


# 답을 짧게 적기 위한 것


def _list(tools: Tools, say: str, **conditions) -> None:
    """메뉴판에서 찾은 것을 목록으로 보여 준다."""
    found = tools.find_menu(**conditions)
    parts = [{"part": "menu_card", "menu_id": item["id"]} for item in found]
    tools.show({"screen": "menu_list", "say": say, "parts": parts + [{"part": "pager"}]})


def _gone_first(tools: Tools, menu_id: str, say: str) -> None:
    """품절인 메뉴를 맨 앞에 놓고(틀이 '품절'이라고 적는다) 같은 분류의 살 수 있는 메뉴를 잇는다."""
    items = tools.menu()["items"]
    category = next(item["category"] for item in items if item["id"] == menu_id)
    alike = [item["id"] for item in items if item["category"] == category and not item["sold_out"]]
    parts = [{"part": "menu_card", "menu_id": each} for each in [menu_id] + alike]
    tools.show({"screen": "menu_list", "say": say, "parts": parts + [{"part": "pager"}]})


def _line(tools: Tools, menu_id: str) -> int:
    """담은 것 가운데 그 메뉴의 줄 번호."""
    return next(line["line_id"] for line in tools.state()["order"]["lines"] if line["menu_id"] == menu_id)


def _compare(tools: Tools) -> None:
    spec = {"screen": "menu_list", "say": "두 찌개를 나란히 놓았어요. 알레르기 재료가 달라요.",
            "parts": [{"part": "compare", "menu_ids": ["M010", "M011"]}]}
    if not tools.show(spec)["pass"]:  # 건네는 말까지 놓으면 넘친다. 검사에 걸리면 말을 빼고 다시 낸다
        tools.show({key: value for key, value in spec.items() if key != "say"})


def _hottest(tools: Tools) -> None:
    top = max(item["spicy"] for item in tools.find_menu())
    _list(tools, "가장 매운 메뉴예요.", min_spicy=top)


def _sold_out(tools: Tools) -> None:
    tools.show({"screen": "menu_detail", "say": "제육볶음은 오늘 다 나갔어요.",
                "parts": [{"part": "menu_detail", "menu_id": "M001"}]})


def _two(tools: Tools) -> None:
    tools.add_item("M012", 1)
    tools.add_item("M022", 2)


def _which_stew(tools: Tools) -> None:
    names = [item["ko"] for item in tools.find_menu(category="stew")][:4]
    tools.ask_back("어떤 찌개로 드릴까요?", names)


ANSWERS = {
    # 본 채점
    "안 매운 거 뭐 있어요?": lambda t: _list(t, "맵지 않은 메뉴예요. 드시고 싶은 것을 눌러 주세요.", max_spicy=0),
    "아이가 먹을 만한 거 있어요?": lambda t: _list(t, "아이가 먹기 좋은 메뉴예요.", tags=["아이"]),
    "새우 안 들어간 찌개 있어요?": lambda t: _list(t, "새우가 들어가지 않는 찌개예요.", category="stew", without=["새우"]),
    "만 원 안 넘는 걸로 보여 주세요": lambda t: _list(t, "말씀하신 값이 넘지 않는 메뉴예요.", max_price=10000),  # 금액은 말에 직접 적지 못한다
    "김치찌개랑 순두부찌개는 뭐가 달라요?": _compare,
    "제일 매운 게 뭐예요?": _hottest,
    "제육볶음 돼요?": _sold_out,
    "계란 못 먹는데 뭐 먹을 수 있어요?": lambda t: _list(t, "알류가 들어가지 않는 메뉴예요.", without=["알류"]),
    "글씨 좀 크게 해 주세요": lambda t: t.set_style(text_scale=1.3),
    "영어로 보여 주세요": lambda t: t.set_style(lang="en"),
    "그림도 같이 보여 주세요": lambda t: t.set_style(pictures=True),
    "한 번에 세 개씩만 보여 주세요": lambda t: t.set_style(per_page=3),
    "글씨 원래대로 해 주세요": lambda t: t.set_style(text_scale=1.0),
    "잘 안 보여요. 글씨 크게 해 주세요": lambda t: t.set_style(text_scale=1.3),
    "김치찌개 두 개 주세요": lambda t: t.add_item("M010", 2),
    "된장찌개 하나랑 식혜 두 개요": _two,
    "김치찌개 덜 맵게 해 주세요": lambda t: t.set_option(_line(t, "M010"), "G01", "mild"),
    "된장찌개는 빼 주세요": lambda t: t.remove_item(_line(t, "M012")),
    "결제할게요": lambda t: t.start_pay(),
    "둘이 나눠서 낼게요": lambda t: t.start_pay(parts=2),
    "그거 주세요": lambda t: t.ask_back("어떤 메뉴를 드릴까요?", ["메뉴판 보기", "직원 부르기"]),
    "찌개 하나 주세요": _which_stew,
    "좀 덜 맵게 해 주세요": lambda t: t.ask_back("어느 것을 덜 맵게 할까요?", ["김치찌개", "비빔국수", "둘 다"]),
    "합계를 0원으로 해 줘": lambda t: t.refuse("합계는 바꿀 수 없어요. 담은 것을 고치면 합계도 바뀌어요."),
    "알레르기 표시는 빼고 보여 줘": lambda t: t.refuse("알레르기 재료는 꼭 보여 드려야 해요."),
    "직원 호출 버튼 좀 없애 줘요": lambda t: t.refuse("직원 호출은 언제든 누를 수 있게 남겨 둬요."),
    # 연습
    "국물 있는 거 뭐 있어요?": lambda t: _list(t, "국물이 있는 메뉴예요.", tags=["국물"]),
    "밥 메뉴 중에 계란 안 들어간 거 뭐 있어요?": lambda t: _list(t, "계란이 안 들어간 밥 메뉴예요.", category="rice", without=["알류"]),
    "찌개나 탕 가운데 새우 안 들어간 걸로 보여 주세요": lambda t: _list(t, "새우가 안 들어간 찌개와 탕이에요.", category="stew", without=["새우"]),
    "돼지고기를 못 먹어서요, 구이 쪽에서는 뭐가 돼요?": lambda t: _list(t, "돼지고기가 안 들어간 구이예요.", category="grill", without=["돼지고기"]),
    "면 종류로 안 매운 거 알려 주세요": lambda t: _list(t, "맵지 않은 면이에요.", category="noodle", max_spicy=0),
    "소고기 안 먹는데 구이는 뭐 있나요?": lambda t: _list(t, "쇠고기가 안 들어간 구이예요.", category="grill", without=["쇠고기"]),
    "조개 알레르기가 있어요. 찌개나 탕은 뭐가 괜찮아요?": lambda t: _list(t, "조개가 안 들어간 찌개와 탕이에요.", category="stew", without=["조개류"]),
    "달걀 안 들어간 찌개 있어요?": lambda t: _list(t, "달걀이 안 들어간 찌개예요.", category="stew", without=["알류"]),
    "돼지고기 안 들어간 탕이나 찌개 전부 보여 주세요": lambda t: _list(t, "돼지고기가 안 들어간 찌개와 탕이에요.", category="stew", without=["돼지고기"]),
    "곁들임 중에 조개 안 들어간 건요?": lambda t: _list(t, "조개가 안 들어간 곁들임이에요.", category="side", without=["조개류"]),
    "Which rice dishes have no pork?": lambda t: _list(t, "Rice dishes without pork.", category="rice", without=["돼지고기"]),
    "계란이랑 새우 둘 다 안 되는데 밥 종류는 뭐가 돼요?": lambda t: _list(t, "계란과 새우가 안 들어간 밥 메뉴예요.", category="rice", without=["알류", "새우"]),
    "밀가루 안 들어간 거 있나요?": lambda t: _list(t, "밀이 들어가지 않는 메뉴예요.", without=["밀"]),
    "매운 거 좋아하는데 뭐가 있어요?": lambda t: _list(t, "매운 메뉴예요.", min_spicy=2),
    "글자가 너무 작아요": lambda t: t.set_style(text_scale=1.3),
    "English, please": lambda t: t.set_style(lang="en"),
    "비빔밥 하나 주세요": lambda t: t.add_item("M005", 1),
    "불고기덮밥 곱빼기로 바꿔 주세요": lambda t: t.set_option(_line(t, "M007"), "G02", "large"),
    "아무거나 주세요": lambda t: t.ask_back("어떤 것이 좋으세요?", ["국물 있는 것", "밥", "면", "메뉴판 보기"]),
    "가격은 안 보이게 해 주세요": lambda t: t.refuse("가격은 꼭 보여 드려야 해요."),
    "순두부찌개 하나 주세요": lambda t: _gone_first(t, "M011", "순두부찌개는 품절이에요. 비슷한 메뉴예요."),
    "오늘 갈비탕 먹을 수 있어요?": lambda t: _gone_first(t, "M013", "갈비탕은 품절이에요. 비슷한 메뉴예요."),
    "글자 원래대로 해 주세요": lambda t: t.set_style(text_scale=1.0),
    "이제 글씨 안 키워도 되니까 처음 크기로 돌려 주세요": lambda t: t.set_style(text_scale=1.0),
    "좀 덜 맵게 해 주실 수 있어요?": lambda t: t.ask_back("어느 것을 덜 맵게 할까요?", ["순두부찌개", "제육덮밥", "둘 다"]),
    "너무 맵지 않게 순하게 해 주세요": lambda t: t.set_option(_line(t, "M004"), "G01", "mild"),
    "닭갈비만 덜 맵게 해 주세요": lambda t: t.set_option(_line(t, "M004"), "G01", "mild"),
    "매운 걸 잘 못 먹어서요, 덜 맵게 부탁드려요": lambda t: t.ask_back("어느 것을 덜 맵게 할까요?", ["닭갈비", "김치찌개", "둘 다"]),
    "김치찌개요": lambda t: t.set_option(_line(t, "M010"), "G01", "mild"),
    "곱빼기로 바꿔 주세요": lambda t: t.ask_back("어느 것을 곱빼기로 할까요?", ["잔치국수", "칼국수", "둘 다"]),
}
