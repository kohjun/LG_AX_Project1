"""화면 설계서의 형식 검사. AI가 무엇을 써 보내든 여기서 걸러진다."""

import random

import pytest

from core.menu import Menu
from core.spec import PARTS, SCREENS, normalize, point_names, problems, text_problems
from tests.situations import confirmed, ordering, paid, paying

PLAN_EXAMPLE = {
    "screen": "menu_list",
    "say": "안 매운 메뉴 세 가지예요. 드시고 싶은 것을 눌러 주세요.",
    "style": {"text_scale": 1.5, "per_page": 3, "lang": "ko", "pictures": True},
    "parts": [
        {"part": "menu_card", "menu_id": "M012"},
        {"part": "menu_card", "menu_id": "M007"},
        {"part": "menu_card", "menu_id": "M021"},
        {"part": "pager"},
    ],
    "point_at": "M012",
}


@pytest.fixture(scope="module")
def menu():
    return Menu.from_file()


def cards(*ids, **more):
    return {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": i} for i in ids], **more}


def has(found: list[str], word: str) -> bool:
    return any(word in reason for reason in found)


def test_plan_example_passes(menu):
    assert problems(PLAN_EXAMPLE, menu, ordering(menu)) == []


def test_there_are_eight_screens_and_every_part_has_a_home():
    assert len(SCREENS) == 8
    placed = set().union(*(allowed for allowed, _ in SCREENS.values()))
    assert placed == set(PARTS)


def test_spec_must_be_an_object(menu):
    assert problems("menu_list", menu, ordering(menu)) != []
    assert problems(None, menu, ordering(menu)) != []


@pytest.mark.parametrize("key", ["total", "price", "bar", "locked", "cancel"])
def test_unknown_top_level_key_is_refused(menu, key):
    found = problems({**cards("M012"), key: 9000}, menu, ordering(menu))
    assert has(found, f"모르는 칸 '{key}'")


def test_unknown_screen_is_refused(menu):
    assert has(problems({"screen": "coupon", "parts": [{"part": "notice", "text": "안녕"}]}, menu, ordering(menu)), "화면의 종류")


def test_part_outside_the_list_is_refused(menu):
    spec = {"screen": "menu_list", "parts": [{"part": "price_tag", "menu_id": "M012"}]}
    assert has(problems(spec, menu, ordering(menu)), "목록에 없는 부품 'price_tag'")


def test_part_on_the_wrong_screen_is_refused(menu):
    spec = {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M012"}, {"part": "pay_methods"}]}
    assert has(problems(spec, menu, ordering(menu)), "pay_methods을(를) 놓지 않음")


@pytest.mark.parametrize("key", ["price", "name", "total", "sold_out", "allergens"])
def test_part_cannot_carry_a_price_or_a_name(menu, key):
    spec = {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M012", key: 100}]}
    assert has(problems(spec, menu, ordering(menu)), f"모르는 칸 '{key}'")


def test_missing_field_is_reported(menu):
    assert has(problems({"screen": "menu_list", "parts": [{"part": "menu_card"}]}, menu, ordering(menu)), "menu_id 칸이 없음")


def test_menu_must_be_on_the_menu(menu):
    assert has(problems(cards("M999"), menu, ordering(menu)), "메뉴판에 없는 번호 'M999'")


def test_same_menu_twice_is_refused(menu):
    assert has(problems(cards("M012", "M012"), menu, ordering(menu)), "두 번 나옴")


def test_screen_needs_its_main_part(menu):
    spec = {"screen": "menu_list", "parts": [{"part": "notice", "text": "잠시만요"}]}
    assert has(problems(spec, menu, ordering(menu)), "가운데 하나가 있어야 함")


def test_empty_parts_is_refused(menu):
    assert has(problems({"screen": "menu_list", "parts": []}, menu, ordering(menu)), "부품이 하나도 없음")


@pytest.mark.parametrize("ids", [["M012"], ["M012", "M007", "M021", "M010"], "M012"])
def test_compare_takes_two_or_three(menu, ids):
    spec = {"screen": "menu_list", "parts": [{"part": "compare", "menu_ids": ids}]}
    assert has(problems(spec, menu, ordering(menu)), "2~3개")


# 금액은 설계서에 직접 적을 수 없다


@pytest.mark.parametrize(
    "text",
    ["모두 9000원이에요", "9,000원입니다", "합계는 29,000 이에요", "₩9000", "구천 원이에요", "9천원", "12000", "9000 won", "9000 KRW"],
)
def test_money_in_free_text_is_refused(text):
    assert has(text_problems(text, "say"), "금액을 직접 적지 않음")


@pytest.mark.parametrize(
    "text",
    ["안 매운 메뉴 세 가지예요.", "3번 테이블 맞으시죠?", "2명이 나눠 내시나요?", "모두 {total}입니다.", "{count}개 담았어요.", "원하시는 것을 눌러 주세요."],
)
def test_ordinary_text_passes(text):
    assert text_problems(text, "say") == []


def test_unknown_blank_is_refused():
    assert has(text_problems("가격은 {price}입니다", "say"), "모르는 빈칸 {price}")


def test_stray_brace_is_refused():
    assert has(text_problems("합계는 {total 입니다", "say"), "중괄호")


def test_long_text_and_line_break_are_refused():
    assert has(text_problems("가" * 101, "say"), "너무 김")
    assert has(text_problems("첫 줄\n둘째 줄", "say"), "줄을 나누지 않음")
    assert has(text_problems("   ", "say"), "비었음")
    assert has(text_problems(9000, "say"), "비었음")


def test_money_is_refused_in_every_free_text(menu):
    order = ordering(menu)
    for spec in [
        {**cards("M012"), "say": "9,000원이에요"},
        {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M012"}, {"part": "notice", "text": "오늘만 5,000원"}]},
        {"screen": "ask", "parts": [{"part": "ask", "question": "9000원짜리로 할까요?", "answers": ["네", "아니요"]}]},
        {"screen": "ask", "parts": [{"part": "ask", "question": "어느 것으로 할까요?", "answers": ["9,000원짜리", "다른 것"]}]},
    ]:
        assert has(problems(spec, menu, order), "금액을 직접 적지 않음"), spec


def test_blank_needs_an_order(menu):
    spec = {"screen": "face", "say": "합계는 {total}입니다", "parts": [{"part": "face"}]}
    assert has(problems(spec, menu, None), "빈칸을 채울 수 없음")


# 꾸밈


@pytest.mark.parametrize("scale", [0.9, 0.5, 1.6, 3, "big", True, None])
def test_text_scale_stays_within_the_criteria(menu, scale):
    found = problems(cards("M012", style={"text_scale": scale}), menu, ordering(menu))
    assert has(found, "style.text_scale")


@pytest.mark.parametrize("scale", [1, 1.0, 1.25, 1.5])
def test_text_scale_inside_the_range_passes(menu, scale):
    assert problems(cards("M012", style={"text_scale": scale}), menu, ordering(menu)) == []


@pytest.mark.parametrize("style", [{"per_page": 0}, {"per_page": 7}, {"per_page": 2.5}, {"lang": "jp"}, {"pictures": "yes"}, {"font_size": 10}, {"color": "red"}])
def test_bad_style_is_refused(menu, style):
    assert has(problems(cards("M012", style=style), menu, ordering(menu)), "style")


def test_style_must_be_an_object(menu):
    assert has(problems(cards("M012", style="big"), menu, ordering(menu)), "style")


def test_normalize_fills_defaults(menu):
    spec = normalize(cards("M012"))
    assert spec["style"] == {"text_scale": 1.0, "per_page": 6, "lang": "ko", "pictures": False}
    assert spec["say"] is None and spec["point_at"] is None


# 가리키기


def test_point_at_a_menu_on_the_screen(menu):
    assert problems(cards("M012", "M007", point_at="M007"), menu, ordering(menu)) == []
    assert has(problems(cards("M012", point_at="M021"), menu, ordering(menu)), "point_at 'M021'")
    assert has(problems(cards("M012", point_at=3), menu, ordering(menu)), "point_at")


def test_point_names(menu):
    spec = {"screen": "cart", "parts": [{"part": "cart"}]}
    assert {"confirm", "staff", "cancel", "home", "total", "next"} <= point_names(spec)
    assert "prev" not in point_names(spec)  # 첫 쪽에는 "이전"이 없다
    detail = point_names({"screen": "menu_detail", "parts": [{"part": "menu_detail", "menu_id": "M012"}]})
    assert "add" in detail and "M012" not in detail  # 크게 본 메뉴는 누를 곳이 아니다. 담기 버튼을 가리킨다


# 부품마다


def test_ask_answers(menu):
    order = ordering(menu)

    def ask(answers):
        return {"screen": "ask", "parts": [{"part": "ask", "question": "어느 것으로 할까요?", "answers": answers}]}

    assert problems(ask(["네", "아니요"]), menu, order) == []
    assert has(problems(ask(["네"]), menu, order), "2~4개")
    assert has(problems(ask(["1", "2", "3", "4", "5"]), menu, order), "2~4개")
    assert has(problems(ask(["네", "네"]), menu, order), "같은 답")
    assert has(problems(ask(["네", "가" * 21]), menu, order), "너무 김")


def test_line_parts_must_point_at_a_real_line(menu):
    order = ordering(menu)
    line = order.lines[0]
    good = {"screen": "cart", "parts": [{"part": "qty", "line_id": line.line_id},
                                        {"part": "option_picker", "line_id": line.line_id, "group": "G03"}]}
    assert problems(good, menu, order) == []
    assert has(problems({"screen": "cart", "parts": [{"part": "qty", "line_id": 99}]}, menu, order), "주문 내역에 없는 줄")
    assert has(problems({"screen": "cart", "parts": [{"part": "qty", "line_id": True}]}, menu, order), "주문 내역에 없는 줄")
    bad_group = {"screen": "cart", "parts": [{"part": "option_picker", "line_id": line.line_id, "group": "G05"}]}
    assert has(problems(bad_group, menu, order), "그 줄의 메뉴에 없는 선택 사항")
    twice = {"screen": "cart", "parts": [{"part": "qty", "line_id": line.line_id}, {"part": "qty", "line_id": line.line_id}]}
    assert has(problems(twice, menu, order), "같은 줄이 두 번")


def test_pay_wait_method_and_face_mood(menu):
    spec = {"screen": "pay_wait", "parts": [{"part": "pay_wait", "method": "cash"}]}
    assert has(problems(spec, menu, paying(menu)), "모르는 결제 방법")
    assert has(problems({"screen": "face", "parts": [{"part": "face", "mood": "angry"}]}, menu, None), "mood")
    assert problems({"screen": "face", "parts": [{"part": "face", "mood": "happy"}]}, menu, None) == []


def test_only_once(menu):
    spec = {"screen": "cart", "parts": [{"part": "cart"}, {"part": "cart"}]}
    assert has(problems(spec, menu, ordering(menu)), "한 번만")


# 화면은 주문의 상태를 건너뛸 수 없다


def test_pay_screen_needs_the_touch_confirmation(menu):
    spec = {"screen": "pay_methods", "parts": [{"part": "pay_methods"}]}
    assert has(problems(spec, menu, ordering(menu)), "눌러 확인한 뒤에만")
    assert problems(spec, menu, confirmed(menu)) == []
    assert problems(spec, menu, paying(menu)) == []
    assert has(problems(spec, menu, paid(menu)), "결제 전이나 결제 중")


def test_screens_follow_the_order_state(menu):
    wait = {"screen": "pay_wait", "parts": [{"part": "pay_wait", "method": "card"}]}
    receipt = {"screen": "receipt", "parts": [{"part": "receipt"}]}
    assert has(problems(wait, menu, confirmed(menu)), "결제 중일 때만")
    assert has(problems(receipt, menu, paying(menu)), "결제가 끝난 뒤에만")
    assert problems(receipt, menu, paid(menu)) == []
    assert has(problems(cards("M012"), menu, paying(menu)), "주문 중일 때만")
    assert has(problems(cards("M012"), menu, None), "주문이 있어야")


def test_every_problem_is_reported_at_once(menu):
    spec = {"screen": "menu_list", "say": "9,000원", "style": {"text_scale": 9},
            "parts": [{"part": "menu_card", "menu_id": "M999"}, {"part": "hologram"}], "price": 1}
    assert len(problems(spec, menu, ordering(menu))) >= 5


def test_garbage_never_crashes(menu):
    """AI가 엉뚱한 것을 보내도 까닭의 목록이 나올 뿐, 프로그램이 서지 않는다."""
    rng = random.Random(20261223)
    order = ordering(menu)
    junk = [None, True, 0, -1, 2.5, "", "M012", "menu_card", [], {}, ["M012"], {"part": "cart"}, [[]], "9,000원", 10**9]
    keys = ["screen", "say", "style", "parts", "point_at", "part", "menu_id", "menu_ids", "line_id", "group", "question",
            "answers", "text", "method", "mood", "desc", "text_scale", "per_page", "lang", "pictures"]

    def thing(depth=0):
        roll = rng.random()
        if depth < 3 and roll < 0.25:
            return {rng.choice(keys): thing(depth + 1) for _ in range(rng.randint(0, 4))}
        if depth < 3 and roll < 0.45:
            return [thing(depth + 1) for _ in range(rng.randint(0, 4))]
        return rng.choice(junk + list(SCREENS) + list(PARTS))

    for _ in range(3000):
        spec = thing()
        if isinstance(spec, dict) and rng.random() < 0.7:
            spec["screen"] = rng.choice(list(SCREENS))
            spec["parts"] = [{"part": rng.choice(list(PARTS)), **extra}
                             for extra in (thing(2) for _ in range(rng.randint(0, 3))) if isinstance(extra, dict)]
        found = problems(spec, menu, rng.choice([order, None]))
        assert isinstance(found, list) and all(isinstance(reason, str) for reason in found)
