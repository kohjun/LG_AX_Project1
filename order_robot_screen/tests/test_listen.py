"""듣기의 시험. 아는 말은 규칙으로 알아듣고, 조금이라도 다른 말이 섞이면 새 말로 넘긴다."""

import pytest

from core.menu import Menu
from maker.listen import listen


@pytest.fixture(scope="module")
def menu():
    return Menu.from_file().to_dict()


@pytest.mark.parametrize("say, do", [
    ("글자가 너무 작아요", "bigger"),
    ("잘 안 보여요", "bigger"),
    ("글씨 좀 크게 해 주세요", "bigger"),
    ("눈이 나빠서 글자 좀 키워 주세요", "bigger"),
    ("Bigger text, please", "bigger"),
    ("I can't read it", "bigger"),
    ("글씨가 너무 커요", "smaller"),
    ("원래대로 해 주세요", "reset"),
    ("글자 크기 처음처럼 돌려 주세요", "reset"),
    ("글씨 다시 되돌려 주세요", "reset"),
    ("보통 크기로요", "reset"),
    ("normal size please", "reset"),
    ("English, please", "lang"),
    ("영어로 보여 주세요", "lang"),
    ("영어 메뉴판 있나요?", "lang"),
    ("한국어로 해 주세요", "lang"),
    ("결제할게요", "pay"),
    ("계산이요", "pay"),
    ("Check, please", "pay"),
    ("담은 거 보여 주세요", "cart"),
    ("뭐 담았죠?", "cart"),
    ("메뉴판 보여 주세요", "menu"),
    ("처음으로", "menu"),
    ("직원 불러 주세요", "staff"),
    ("저기요 사장님 좀 불러 주세요", "staff"),
    ("주문 취소해 주세요", "cancel"),
])
def test_known_sayings(say, do, menu):
    assert listen(say, menu)["do"] == do


def test_how_much_bigger_and_which_language_and_how_to_pay(menu):
    assert listen("글자가 너무 작아요", menu) == {"do": "bigger", "most": False}
    assert listen("글씨 아주 크게요", menu) == {"do": "bigger", "most": True}
    assert listen("English, please", menu)["lang"] == "en" and listen("한글로 보여 주세요", menu)["lang"] == "ko"
    assert listen("카드로 계산할게요", menu)["method"] == "card"
    assert listen("폰으로 결제할게요", menu)["method"] == "mobile"
    assert listen("결제할게요", menu)["method"] is None


@pytest.mark.parametrize("say, items", [
    ("비빔밥 하나 주세요", {"M005": 1}),
    ("된장찌개요", {"M012": 1}),
    ("고등어구이요", {"M003": 1}),  # 이름의 끝 글자 '이'를 조사로 떼지 않는다
    ("고기만두 두 개 주세요", {"M020": 2}),  # 이름의 끝 글자 '두'를 개수로 읽지 않는다
    ("만두 하나요", {"M020": 1}),  # 이름의 일부만 말해도 하나뿐이면 그 메뉴다
    ("불고기 주세요", {"M002": 1}),  # 불고기덮밥이 아니다. 이름이 똑같은 메뉴가 먼저다
    ("식혜 3잔", {"M022": 3}),
    ("비빔밥 하나랑 식혜 둘 주세요", {"M005": 1, "M022": 2}),
    ("된장찌개랑 김치찌개 주세요", {"M012": 1, "M010": 1}),
    ("비빔밥 하나, 비빔밥 하나 주세요", {"M005": 2}),
    ("two bibimbap please", {"M005": 2}),
    ("I'd like a bulgogi", {"M002": 1}),
    ("a rolled omelet please", {"M021": 1}),
])
def test_a_menu_name_with_a_count_is_an_order(say, items, menu):
    heard = listen(say, menu)
    assert heard["do"] == "add" and {item["menu_id"]: item["qty"] for item in heard["items"]} == items


def test_a_bare_menu_name_opens_that_menu(menu):
    assert listen("비빔밥", menu) == {"do": "open", "menu_id": "M005"}
    assert listen("고기만두", menu) == {"do": "open", "menu_id": "M020"}
    assert listen("Bibimbap", menu) == {"do": "open", "menu_id": "M005"}


def test_a_name_shared_by_several_menus_is_not_guessed(menu):
    assert listen("찌개 하나 주세요", menu) == {"do": "which", "menu_ids": ["M010", "M011", "M012"], "qty": 1, "want": True}
    assert listen("국수 2개", menu)["menu_ids"] == ["M015", "M016", "M017"] and listen("국수 2개", menu)["qty"] == 2
    assert listen("찌개", menu)["want"] is False


@pytest.mark.parametrize("say", [
    "국물 있는 거 뭐 있어요?",
    "아이가 먹을 만한 거 있어요?",
    "아무거나 주세요",
    "이거 주세요",
    "콜라 하나 주세요",  # 메뉴 이름이 아니라 탄산음료의 선택 사항이다
    "된장찌개 말고 김치찌개로 바꿔 주세요",
    "된장찌개랑 김치찌개",  # 달라는 말인지 견줘 달라는 말인지 알 수 없다
    "김치찌개 매워요?",
    "비빔밥 빼 주세요",
    "불고기덮밥 곱빼기로 바꿔 주세요",
    "글씨 크게 하고 비빔밥 하나 주세요",  # 두 가지 일이 섞였다
    "안 매운 찌개 주세요",
    "크게 한 그릇 주세요",
    "가격은 안 보이게 해 주세요",
    "결제는 어떻게 해요?",
    "카드 말고 현금 돼요?",
    "찌개 하나랑 비빔밥 하나 주세요",  # 하나가 모호하면 통째로 넘긴다
    "",
    "   ",
    "비빔밥 " * 30,
])
def test_anything_else_is_new_speech(say, menu):
    assert listen(say, menu) is None


def test_it_reads_the_menu_it_is_given(menu):
    other = {**menu, "items": [{**menu["items"][0], "id": "X1", "ko": "떡볶이", "en": "Tteokbokki"}]}
    assert listen("떡볶이 하나 주세요", other) == {"do": "add", "items": [{"menu_id": "X1", "qty": 1}]}
    assert listen("떡볶이 하나 주세요", menu) is None and listen("비빔밥 하나 주세요", other) is None


def test_not_a_string_is_not_speech(menu):
    assert listen(None, menu) is None and listen(12, menu) is None
