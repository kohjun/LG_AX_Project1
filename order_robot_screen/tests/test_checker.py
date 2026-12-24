"""검사기. 좋은 화면은 통과시키고, 망가진 화면은 어느 기준에 걸렸는지 까닭과 함께 돌려보낸다.

틀이 그린 화면을 일부러 망가뜨려서 기준마다 걸리는지 본다. 틀 자체가 틀렸을 때도 걸리는지 본다.
"""

import copy
import random

import pytest

import check as report_tool
from core import draw, frame
from core.checker import ACTS, IDS, MAX_FAILS, _Run, check, check_spec, contrast, summary
from core.frame import fill
from core.layout import Item
from core.menu import Menu
from core.order import Order
from core.screens import basic, sample_order, samples
from core.spec import LANGS, point_names, problems
from core.textsize import criteria
from tests.situations import all_pages, confirmed, ordering, paid, paying, random_spec
from tests.test_spec import PLAN_EXAMPLE, cards

CART = {"screen": "cart", "parts": [{"part": "cart"}]}


@pytest.fixture()
def menu():
    return Menu.from_file()


def ids(result: dict) -> set[str]:
    return {fail["id"] for fail in result["fails"]}


def fails(result: dict, cid: str) -> list[dict]:
    return [fail for fail in result["fails"] if fail["id"] == cid]


def find(screen, **want) -> Item:
    return next(item for item in screen.items if all(getattr(item, key) == value for key, value in want.items()))


def children(screen, button: Item) -> list[Item]:
    return [item for item in screen.items if item.owner == screen.items.index(button)]


def plan(menu):
    order = ordering(menu)
    return fill(PLAN_EXAMPLE, menu, order), order


# 결과의 모양


def test_good_screen_passes_with_a_full_table(menu):
    screen, order = plan(menu)
    result = check(screen, menu, order)
    assert result["pass"] is True and result["fails"] == []
    assert [row["id"] for row in result["table"]] == list(IDS) == list(criteria()["criteria"])
    for row in result["table"]:
        rule = criteria()["criteria"][row["id"]]
        assert row["pass"] is True and row["name"] == rule["name"] and row["need"] == rule["need"] and row["got"]
    got = {row["id"]: row["got"] for row in result["table"]}
    assert got["C1"] == "가장 작은 글자 12.0mm"
    assert got["C5"] == "직원 호출, 처음으로, 취소, 합계, 가격 있음"
    assert got["C6"] == "금액 4개가 메뉴판, 주문과 같음"  # 메뉴 셋의 가격과 합계
    assert got["C8"] == "M012을(를) 가리킴. 첫 쪽에 있고 눌림"
    assert summary(result) == "통과"


def test_fail_has_the_four_fields_of_the_plan(menu):
    result = check_spec(cards("M012", say="가 " * 50), menu, ordering(menu))
    assert result["pass"] is False and result["fails"]
    for fail in result["fails"]:
        assert set(fail) == {"id", "where", "got", "need"}
        assert all(isinstance(value, str) and value for value in fail.values())
    assert summary(result).startswith("탈락: C7 건네는 말: ")


@pytest.mark.parametrize("lang", LANGS)
def test_every_basic_screen_passes_in_every_situation(menu, lang):
    """기본 화면은 AI가 실패했을 때 물러날 자리다. 메뉴 23개 하나하나, 꽉 찬 주문에서도 통과해야 한다."""
    names = []
    for name, spec, order in samples(menu, lang):
        result = check_spec(spec, menu, order)
        assert result["pass"], (name, result["fails"])
        names.append(name.split(" ")[0].split("(")[0])
    assert set(names) == {"face", "menu_list", "menu_detail", "cart", "ask", "pay_methods", "pay_wait", "receipt"}
    assert names.count("menu_detail") == len(menu)


def test_the_report_tool_passes_and_counts(menu, capsys):
    result = report_tool.run(menu)
    assert result["pass"] and result["failed"] == [] and result["checked"] == len(result["rows"]) > 60
    assert "탈락 0가지" in report_tool.report(result)
    assert report_tool.main([]) == 0 and "통과  ko  face" in capsys.readouterr().out
    assert report_tool.main(["--what"]) == 2


def test_the_report_tool_catches_a_menu_change(menu, capsys):
    """가게에서 메뉴 설명을 아주 길게 고치면 그 메뉴의 화면이 넘친다. 보고서가 그것을 알린다."""
    data = menu.to_dict()
    target = next(item for item in data["items"] if item["id"] == "M012")
    target["desc_ko"] = "뚝배기에 끓여 낸 구수한 된장찌개입니다 " * 12
    target["desc_en"] = "A hearty soybean paste stew served boiling " * 12
    changed = Menu(data)
    result = report_tool.run(changed)
    assert not result["pass"]
    assert {row["screen"] for row in result["failed"]} == {"menu_detail M012"}
    assert all(fail["id"] == "C7" for row in result["failed"] for fail in row["fails"])
    assert "탈락  ko  menu_detail M012" in report_tool.report(result)


# C1 글자 높이


def test_c1_small_text_fails(menu):
    screen, order = plan(menu)
    name = find(screen, where="menu_card M012의 이름")
    name.size = 60
    result = check(screen, menu, order)
    assert ids(result) == {"C1"}
    assert fails(result, "C1") == [{"id": "C1", "where": "menu_card M012의 이름", "got": "글자 높이 7.8mm", "need": "12mm 이상"}]


def test_c1_follows_the_criteria_file(menu):
    """기준은 코드가 아니라 기준표에 있다. 기준을 13mm로 올리면 같은 화면이 탈락한다."""
    screen, order = plan(menu)
    rules = copy.deepcopy(criteria())
    rules["criteria"]["C1"]["min_mm"] = 13
    result = check(screen, menu, order, rules)
    assert ids(result) == {"C1"} and "13mm 이상" in result["fails"][0]["need"]
    assert check(screen, menu, order)["pass"]


def test_c1_catches_a_frame_that_draws_too_small(menu, monkeypatch):
    monkeypatch.setattr(frame, "font_px", lambda scale=1.0, rules=None: 70)
    order = ordering(menu)
    result = check(fill(cards("M012"), menu, order), menu, order)
    assert "C1" in ids(result) and "9.1mm" in fails(result, "C1")[0]["got"]


# C2 대비


def test_contrast_matches_known_values():
    assert round(contrast("ink", "paper"), 1) == 16.2
    assert round(contrast("price", "point"), 1) == 5.2  # 이 화면에서 가장 낮은 글의 대비
    assert contrast("paper", "onfill") == 1.0


def test_c2_text_the_same_color_as_its_background_fails(menu):
    screen, order = plan(menu)
    find(screen, where="menu_card M007의 이름").fg = "onfill"  # 흰 바탕에 흰 글
    result = check(screen, menu, order)
    assert ids(result) == {"C2"}
    assert fails(result, "C2")[0]["where"] == "menu_card M007의 이름" and "대비 1.00:1" in fails(result, "C2")[0]["got"]


def test_c2_reads_the_colors_that_are_really_painted(menu, monkeypatch):
    """색을 연하게 바꾸면 그리는 쪽도 검사기도 같은 표를 읽으므로 곧바로 걸린다."""
    screen, order = plan(menu)
    monkeypatch.setitem(draw.COLORS, "price", "#F2A7A3")
    result = check(screen, menu, order)
    assert ids(result) == {"C2"} and all("가격" in fail["where"] or "합계" in fail["where"] for fail in fails(result, "C2"))
    assert "--price:#F2A7A3" in draw.html(screen)


def test_c2_background_is_found_from_the_boxes_not_from_the_frames_note(menu):
    """틀이 적어 둔 바탕색(Item.bg)을 믿지 않는다. 그래도 둘은 같아야 한다."""
    for lang in LANGS:
        for _, spec, order in samples(menu, lang):
            for screen in all_pages(spec, menu, order):
                run = _Run(screen, menu, order, criteria())
                for i, item in enumerate(screen.items):
                    if item.kind in ("text", "icon"):
                        assert run.back(i) == item.bg, (spec["screen"], item)
    screen, order = plan(menu)
    row = find(screen, act="open:M012")
    for text in children(screen, row):
        text.bg = "ink"  # 적어 둔 말만 바꿔도
    assert check(screen, menu, order)["pass"]  # 실제로 칠하는 색은 그대로라서 통과한다


def test_c2_a_press_target_must_stand_out(menu):
    screen, order = plan(menu)
    find(screen, act="staff").cls = ""  # 테두리도 바탕도 없는 버튼
    result = check(screen, menu, order)
    assert ids(result) == {"C2"} and "누를 곳과 둘레의 대비 1.00:1" in fails(result, "C2")[0]["got"]


def test_c2_icon_needs_less_than_text(menu):
    screen, order = plan(menu)
    icon = find(screen, icon="cat-stew")
    icon.fg = "price"  # 노란 바탕 위의 붉은 그림: 5.2:1
    assert check(screen, menu, order)["pass"]
    icon.fg = "paper"  # 노란 바탕 위의 흰 그림: 1.4:1
    assert ids(check(screen, menu, order)) == {"C2"}


def test_shapes_table_makes_the_css(menu):
    page = draw.html(plan(menu)[0])
    assert ".b.row{border:3px solid;border-radius:22px;background:var(--paper);border-color:var(--ink)}" in page
    assert ".b.point{border:8px solid;background:var(--point);border-color:var(--ink)}" in page
    assert page.index(".b.btn{") < page.index(".b.on{") < page.index(".b.point{")  # 뒤의 것이 앞의 것을 덮는다
    assert draw.paint("btn on") == ("ink", "ink") and draw.paint("btn on", pointed=True) == ("point", "ink")
    assert draw.paint("notice bare") == ("", "onface") and draw.paint("") == ("", "")
    used = set()
    for lang in LANGS:
        for _, spec, order in samples(menu, lang):
            for screen in all_pages(spec, menu, order):
                used |= {name for item in screen.items if item.kind in ("box", "button") for name in item.cls.split()}
    assert used <= set(draw.SHAPES) and {"row", "sold", "btn", "primary", "on", "tag", "line", "bar", "strip"} <= used


# C3 누를 곳의 크기


@pytest.mark.parametrize("side, passes", [(36, True), (35, False), (24, False)])
def test_c3_size_is_measured_in_mm(menu, side, passes):
    """24 CSS 픽셀은 6.35mm이고, 이 화면에서는 35.3픽셀이다. 화면의 24픽셀(4.3mm)로는 모자란다."""
    screen, order = plan(menu)
    staff = find(screen, act="staff")
    staff.w = staff.h = side
    result = check(screen, menu, order)
    assert ("C3" not in ids(result)) == passes
    if not passes:
        assert fails(result, "C3")[0]["where"] == "잠긴 줄의 직원 호출" and "6.35mm" in fails(result, "C3")[0]["need"]


# C4 색만으로 구분하지 않음


def test_c4_chosen_button_needs_a_mark(menu):
    order = confirmed(menu)
    screen = fill(basic("pay_methods", menu), menu, order)
    assert "고른 것 1곳" in check(screen, menu, order)["table"][3]["got"]
    alone = find(screen, act="split:1")
    next(item for item in children(screen, alone) if item.icon == "check").icon = "up"
    result = check(screen, menu, order)
    assert ids(result) == {"C4"} and fails(result, "C4")[0]["where"] == "split의 1명"


def test_c4_sold_out_needs_the_word(menu):
    order = ordering(menu)
    screen = fill(cards("M001", "M012"), menu, order)
    assert "품절 1곳" in check(screen, menu, order)["table"][3]["got"]
    find(screen, text="품절").text = "끝"
    result = check(screen, menu, order)
    assert ids(result) == {"C4"} and fails(result, "C4")[0]["where"] == "menu_card M001"


def test_c4_pointed_target_needs_the_arrow(menu):
    screen, order = plan(menu)
    find(screen, icon="point").icon = "check"
    result = check(screen, menu, order)
    assert ids(result) == {"C4"} and "가리킨 곳인데" in fails(result, "C4")[0]["got"]


def test_every_pointable_place_gets_an_arrow_that_touches_nothing(menu):
    """가리킬 수 있는 곳은 어디든, 가리키면 화살표가 붙고 그 화살표가 다른 것과 겹치지 않는다."""
    order, done = ordering(menu), 0
    specs = [
        (PLAN_EXAMPLE, order), (basic("menu_list", menu), order), (basic("menu_detail", menu, menu_id="M004"), order),
        (basic("ask", menu), order), (basic("cart", menu), order), (basic("cart", menu, lang="en"), order),
        ({"screen": "menu_list", "parts": [{"part": "compare", "menu_ids": ["M012", "M010"]}]}, order),
        (basic("pay_methods", menu), confirmed(menu)), (basic("pay_wait", menu, method="card"), paying(menu)),
        (basic("receipt", menu), paid(menu)),
    ]
    for spec, state in specs:
        for name in sorted(point_names(spec)):
            result = check_spec({**spec, "point_at": name}, menu, state)
            assert ids(result) <= {"C8"}, (spec["screen"], name, result["fails"])
            if result["pass"]:
                done += 1
                got = result["table"][3]["got"]  # 잠긴 줄의 버튼은 쪽마다 가리켜진다
                assert "가리킨 곳" in got and got.endswith("에 표시가 있음"), (spec["screen"], name)
    assert done >= 25


# C5 잠긴 것


def test_c5_missing_staff_button_fails(menu):
    screen, order = plan(menu)
    staff = find(screen, act="staff")
    staff.act = "home"  # 직원 호출이 다른 버튼이 되어 버림
    result = check(screen, menu, order)
    assert "C5" in ids(result)
    assert fails(result, "C5")[0] == {"id": "C5", "where": "직원 호출", "got": "누를 수 있는 버튼이 화면에 없음", "need": "언제나 있어야 함"}


@pytest.mark.parametrize("grow", [4, 0, -6])
def test_c7_covered_button_fails(menu, grow):
    """이름표만 있으면 되는 것이 아니다. 다른 것에 덮여 보이지 않으면 통과하지 못한다. 가려진 것은 C7이 맡는다."""
    screen, order = plan(menu)
    cancel = find(screen, act="cancel")
    screen.items.append(Item("box", cancel.x - grow, cancel.y - grow, cancel.w + 2 * grow, cancel.h + 2 * grow, cls="tag"))
    result = check(screen, menu, order)
    assert ids(result) == {"C7"} and any("잠긴 줄의 취소" in fail["where"] for fail in result["fails"])
    assert cancel.lock == "cancel" and "cancel" in screen.locked  # 틀의 이름표는 그대로 붙어 있다


@pytest.mark.parametrize("where, lost", [
    ("menu_card M012의 가격", "menu_card M012의 가격"),
    ("잠긴 줄의 합계", "합계"),
])
def test_c5_missing_price_and_total_fail(menu, where, lost):
    screen, order = plan(menu)
    find(screen, where=where, kind="text").amount = None
    result = check(screen, menu, order)
    assert "C5" in ids(result) and fails(result, "C5")[0]["where"] == lost
    assert ids(result) <= {"C5", "C6"}  # 읽어 주는 이름에 남은 금액이 어디에도 없는 금액이 되어 C6에도 걸린다


def test_c5_allergens_must_match_the_menu(menu):
    order = ordering(menu)
    screen = fill(basic("menu_detail", menu, menu_id="M004"), menu, order)
    assert "알레르기 재료" in check(screen, menu, order)["table"][4]["got"]
    line = next(item for item in screen.texts if item.text.startswith("알레르기 재료:"))
    assert "대두, " in line.text
    line.text = line.text.replace("대두, ", "")
    result = check(screen, menu, order)
    assert ids(result) == {"C5"}
    fail = fails(result, "C5")[0]
    assert fail["where"] == "menu_detail M004의 알레르기" and "대두" not in fail["got"] and "대두" in fail["need"]


def test_c5_allergens_follow_a_changed_menu(menu):
    """화면을 그린 뒤에 메뉴판의 알레르기 정보가 바뀌면, 옛 화면은 통과하지 못한다."""
    order = ordering(menu)
    spec = basic("menu_detail", menu, menu_id="M012")
    screen = fill(spec, menu, order)
    data = menu.to_dict()
    item = next(item for item in data["items"] if item["id"] == "M012")
    assert "땅콩" not in item["allergens"]
    item["allergens"] = item["allergens"] + ["땅콩"]
    changed = Menu(data)
    assert "C5" in ids(check(screen, changed, ordering(changed)))
    assert check_spec(spec, changed, ordering(changed))["pass"]  # 다시 그리면 통과한다


def test_c5_confirm_only_after_every_line(menu):
    order = sample_order(menu, full=True)
    pages = all_pages(basic("cart", menu), menu, order)
    assert len(pages) > 2
    first, last = pages[0], pages[-1]
    find(first, kind="button", lock="lines").act = "confirm"  # 첫 쪽에 확인 버튼이 생김
    early = check(first, menu, order)
    assert "주문 내역을 끝까지 보기 전에 확인 버튼이 나옴" in [fail["got"] for fail in fails(early, "C5")]
    find(last, act="confirm").act = "staff"
    late = check(last, menu, order)
    assert "마지막 쪽인데 확인 버튼이 없음" in [fail["got"] for fail in fails(late, "C5")]


def test_c5_cart_and_pay_amounts(menu):
    order = ordering(menu)
    cart = fill(basic("cart", menu), menu, order)
    assert "주문 내역" in check(cart, menu, order)["table"][4]["got"]
    find(cart, where="cart 1번 줄의 값").amount = None
    assert [fail["got"] for fail in fails(check(cart, menu, order), "C5")] == ["그 줄의 값이 보이지 않음"]

    state = paying(menu)
    wait = fill(basic("pay_wait", menu, method="card"), menu, state)
    assert "낼 돈" in check(wait, menu, state)["table"][4]["got"]
    find(wait, where="pay_wait의 낼 돈").amount = None
    assert [fail["where"] for fail in fails(check(wait, menu, state), "C5")] == ["낼 돈"]


def test_c5_catches_a_frame_that_forgets_the_locked_bar(menu, monkeypatch):
    """잠금은 두 겹이다. 틀이 잠긴 줄을 빠뜨리고 제 점검까지 고장 나도 검사기가 잡는다."""
    monkeypatch.setattr(frame._Maker, "bar", lambda self, cv, width, height: None)
    monkeypatch.setattr(frame, "needed_locks", lambda spec, order, last_page=True: set())
    order = ordering(menu)
    screen = fill(cards("M012"), menu, order)
    assert screen.locked == ["price"]
    result = check(screen, menu, order)
    assert ids(result) == {"C5"}
    assert [fail["where"] for fail in fails(result, "C5")] == ["직원 호출", "처음으로", "취소", "합계"]


@pytest.mark.parametrize("spec_of, lost", [
    (lambda menu: basic("cart", menu), "주문 내역 1번 줄"),
    (lambda menu: basic("menu_list", menu), "M010의 가격"),  # 메뉴판의 첫 메뉴
])
def test_c5_catches_a_row_lost_while_paging(menu, monkeypatch, spec_of, lost):
    """쪽을 나누다가 한 줄을 빠뜨리는 틀. 한 쪽씩 보면 멀쩡해서, 모든 쪽을 모아 봐야 보인다."""
    real = frame._paginate

    def lossy(blocks, width, height, per_page):
        pages = real(blocks, width, height, per_page)
        return [pages[0][1:]] + pages[1:] if len(pages[0]) > 1 else pages

    order = ordering(menu)
    spec = spec_of(menu)
    assert check_spec(spec, menu, order)["pass"]
    monkeypatch.setattr(frame, "_paginate", lossy)
    assert all(check(page, menu, order)["pass"] for page in all_pages(spec, menu, order))
    result = check_spec(spec, menu, order)
    assert ids(result) == {"C5"} and lost in [fail["where"] for fail in result["fails"]]


def test_frame_and_checker_agree_on_what_is_locked(menu):
    """잠긴 것의 규칙은 틀과 검사기에 따로 적혀 있다. 둘이 같은 말을 해야 한다."""
    names = {"staff": "직원 호출", "home": "처음으로", "cancel": "취소", "total": "합계", "price": "가격",
             "allergens": "알레르기 재료", "confirm": "결제 전 확인", "amount": "낼 돈"}
    seen = set()
    for lang in LANGS:
        for _, spec, order in samples(menu, lang):
            for screen in all_pages(spec, menu, order):
                found = set(_Run(screen, menu, order, criteria()).all().seen["C5"])
                assert {names[lock] for lock in screen.need} <= found, (spec["screen"], screen.need, found)
                seen |= set(screen.need)
    assert seen == set(names)


# C6 가격 일치


def test_c6_wrong_price_on_screen_fails(menu):
    screen, order = plan(menu)
    price = find(screen, where="menu_card M012의 가격")
    price.text = "8,000원"
    result = check(screen, menu, order)
    assert ids(result) == {"C6"}
    assert fails(result, "C6")[0] == {"id": "C6", "where": "menu_card M012의 가격", "got": "화면의 금액 '8,000원'",
                                      "need": "메뉴판과 주문에서 읽은 '9,000원'"}


def test_c6_price_changed_after_the_screen_was_drawn(menu):
    """가게에서 값을 바꾸면 그 전에 그려 둔 화면은 통과하지 못한다. 다시 그려야 한다."""
    screen, order = plan(menu)
    menu.set_price("M012", 9500)
    result = check(screen, menu, order)
    assert ids(result) == {"C6"}
    assert {"menu_card M012의 가격", "잠긴 줄의 합계"} == {fail["where"] for fail in fails(result, "C6")}
    assert check_spec(PLAN_EXAMPLE, menu, order)["pass"]


def test_c6_order_changed_after_the_screen_was_drawn(menu):
    screen, order = plan(menu)
    order.add_item("M010")
    result = check(screen, menu, order)
    assert ids(result) == {"C6"} and [fail["where"] for fail in fails(result, "C6")] == ["잠긴 줄의 합계"]


def test_c6_amount_from_nowhere_fails(menu):
    screen, order = plan(menu)
    find(screen, where="menu_card M012의 가격").amount = ("price", "M999", 9000)
    result = check(screen, menu, order)
    assert "C6" in ids(result) and "메뉴판에도 주문에도 없는 금액" in fails(result, "C6")[0]["got"]


@pytest.mark.parametrize("text", ["9,000원이에요.", "구천 원이에요.", "₩9,000 only", "12000 주세요."])
def test_c6_money_written_into_free_text_fails(menu, text):
    """설계서 검사가 먼저 막지만, 화면에서도 한 번 더 본다."""
    order = ordering(menu)
    screen = fill(cards("M012", say="드시고 싶은 것을 눌러 주세요."), menu, order)
    find(screen, where="건네는 말", kind="text").text = text
    result = check(screen, menu, order)
    assert ids(result) == {"C6"} and fails(result, "C6")[0]["where"] == "건네는 말"


def test_c6_blank_filled_from_the_order_passes(menu):
    order = ordering(menu)
    spec = cards("M012", say="모두 {total}이에요. {count}개 담았어요.")
    screen = fill(spec, menu, order)
    assert "47,500원" in screen.say and check(screen, menu, order)["pass"]
    order.add_item("M010")  # 그 뒤에 주문이 바뀌면 글의 금액도 틀린 것이 된다
    result = check(screen, menu, order)
    assert ids(result) == {"C6"} and "글의 빈칸" in [fail["where"] for fail in result["fails"]]


def test_c6_spoken_name_must_carry_the_same_amount(menu):
    screen, order = plan(menu)
    row = find(screen, act="open:M012")
    row.label = row.label.replace("9,000원", "900원")
    result = check(screen, menu, order)
    assert ids(result) == {"C6"} and "읽어 주는 이름의 금액 '900원'" == fails(result, "C6")[0]["got"]


def test_c6_catches_a_frame_that_writes_the_wrong_amount(menu, monkeypatch):
    real = frame.won
    monkeypatch.setattr(frame, "won", lambda value, lang="ko": real(value + 100, lang))
    order = ordering(menu)
    result = check(fill(cards("M012"), menu, order), menu, order)
    assert ids(result) == {"C6"} and len(fails(result, "C6")) >= 2


# C7 넘침과 겹침


@pytest.mark.parametrize("spec", [
    cards("M012", say="가 " * 50),
    {"screen": "menu_list", "style": {"text_scale": 1.5},
     "parts": [{"part": "compare", "menu_ids": ["M004", "M010", "M012"]}]},
    {"screen": "menu_detail", "say": "닭갈비는 이런 메뉴예요. 맵기를 고를 수 있어요.", "style": {"text_scale": 1.5},
     "parts": [{"part": "menu_detail", "menu_id": "M004", "desc": True}, {"part": "notice", "text": "잠시만요."}]},
    {"screen": "ask", "style": {"text_scale": 1.5},
     "parts": [{"part": "ask", "question": "어떤 것을 도와드릴까요? 아래에서 하나를 골라 눌러 주세요.",
                "answers": ["메뉴판을 처음부터 보기", "지금까지 담은 것 보기", "매운 것만 골라서 보기", "직원을 불러서 물어보기"]}]},
])
def test_c7_specs_that_do_not_fit_fail_only_c7(menu, spec):
    """AI가 쓴 설계서가 형식에는 맞지만 화면에 다 들어가지 않을 때. 손님은 이 화면을 보지 않는다."""
    order = ordering(menu)
    assert problems(spec, menu, order) == []
    result = check_spec(spec, menu, order)
    assert not result["pass"] and ids(result) == {"C7"}
    row = result["table"][6]
    assert row["id"] == "C7" and row["pass"] is False and all(other["pass"] for other in result["table"] if other["id"] != "C7")


def test_c7_fixing_the_spec_makes_it_pass(menu):
    """까닭을 보고 고치면 통과한다. 여기서는 사람이 고치지만 순서 5에서는 AI가 고친다."""
    order = ordering(menu)
    spec = {"screen": "menu_list", "style": {"text_scale": 1.5},
            "parts": [{"part": "compare", "menu_ids": ["M004", "M010", "M012"]}]}
    assert not check_spec(spec, menu, order)["pass"]
    spec["style"]["text_scale"] = 1.0
    spec["parts"][0]["menu_ids"] = ["M010", "M012"]
    assert check_spec(spec, menu, order)["pass"]


def test_c7_is_measured_without_the_frames_note(menu):
    """틀이 '자리가 모자란다'고 적어 두지 않아도, 놓인 자리만 보고 넘침을 안다."""
    order = ordering(menu)
    spec = {"screen": "menu_list", "style": {"text_scale": 1.5},
            "parts": [{"part": "compare", "menu_ids": ["M004", "M010", "M012"]}]}
    screen = fill(spec, menu, order)
    assert screen.short
    screen.short.clear()
    result = check(screen, menu, order)
    assert ids(result) == {"C7"}
    assert {"화면 밖으로 나감", "서로 겹침"} & {fail["got"] for fail in result["fails"]}


def test_c7_text_wider_than_its_box_fails(menu):
    screen, order = plan(menu)
    name = find(screen, where="menu_card M021의 이름")
    name.text = name.text * 4
    result = check(screen, menu, order)
    assert ids(result) == {"C7"} and any("글이 제 칸보다" in fail["got"] for fail in result["fails"])
    assert name.need_w <= name.w  # 틀이 적어 둔 폭은 그대로다. 검사기는 다시 재서 안다


def test_c7_things_off_the_screen_fail(menu):
    screen, order = plan(menu)
    icon = find(screen, icon="cat-side")
    icon.x = screen.width - 10
    result = check(screen, menu, order)
    assert ids(result) == {"C7"} and "화면 밖으로 나감" in [fail["got"] for fail in result["fails"]]


def test_c7_overlapping_targets_fail(menu):
    screen, order = plan(menu)
    home, cancel = find(screen, act="home"), find(screen, act="cancel")
    moved = home.x - cancel.x
    for item in [cancel] + children(screen, cancel):
        item.x += moved + 40
    result = check(screen, menu, order)
    assert ids(result) == {"C7"}
    assert {"잠긴 줄의 처음으로, 잠긴 줄의 취소"} <= {fail["where"] for fail in result["fails"] if fail["got"] == "서로 겹침"}


def test_c7_many_fails_are_capped(menu):
    order = sample_order(menu, full=True)
    spec = {"screen": "cart", "say": "담은 것이 맞는지 봐 주세요.", "style": {"text_scale": 1.5},
            "parts": [{"part": "qty", "line_id": 1}, {"part": "option_picker", "line_id": 1, "group": "G03"},
                      {"part": "notice", "text": "고칠 것을 눌러 주세요."}, {"part": "cart"}]}
    result = check_spec(spec, menu, order)
    c7 = fails(result, "C7")
    assert ids(result) == {"C7"} and len(c7) == MAX_FAILS + 1
    assert c7[-1]["where"] == "그 밖" and "곳 더 있음" in c7[-1]["got"]


# C8 누를 곳 표시


def test_c8_sold_out_menu_cannot_be_pointed_at(menu):
    result = check_spec(cards("M001", "M012", point_at="M001"), menu, ordering(menu))
    assert ids(result) == {"C8"}
    assert result["fails"] == [{"id": "C8", "where": "point_at M001", "got": "누를 수 없는 곳임(품절이거나 버튼이 아님)",
                                "need": "첫 쪽에 있고 눌리는 한 곳"}]


def test_c8_pointed_place_must_be_on_the_first_page(menu):
    order = ordering(menu)
    result = check_spec({**basic("menu_list", menu), "point_at": "M023"}, menu, order)
    assert ids(result) == {"C8"} and result["pages"] == 5
    assert result["fails"][0]["where"] == "1쪽 point_at M023" and result["fails"][0]["got"] == "5쪽에 있어서 처음에는 보이지 않음"
    assert check_spec({**basic("menu_list", menu), "point_at": "M010"}, menu, order)["pass"]  # 첫 쪽에 있는 메뉴


def test_c8_confirm_cannot_be_pointed_at_before_the_lines_are_read(menu):
    """확인 버튼은 마지막 쪽에 있다. 내역이 여러 쪽이면 가리킬 수 없고, 한 쪽이면 가리킬 수 있다."""
    long_order = sample_order(menu, full=True)
    assert ids(check_spec({**CART, "point_at": "confirm"}, menu, long_order)) == {"C8"}
    short_order = Order(menu, table=2)
    short_order.add_item("M012")
    result = check_spec({**CART, "point_at": "confirm"}, menu, short_order)
    assert result["pass"] and result["pages"] == 1


def test_c8_button_that_is_not_there_in_this_state(menu):
    state = paying(menu)
    result = check_spec({**basic("pay_wait", menu, method="card"), "point_at": "home"}, menu, state)
    assert ids(result) == {"C8"} and result["fails"][0]["got"] == "첫 쪽에 없거나 지금은 없는 버튼임"


def test_c8_every_target_says_what_it_does(menu):
    seen = set()
    for lang in LANGS:
        for _, spec, order in samples(menu, lang):
            for screen in all_pages(spec, menu, order):
                seen |= {target.act.split(":")[0] for target in screen.targets}
    edit = {"screen": "cart", "parts": [{"part": "qty", "line_id": 1}, {"part": "option_picker", "line_id": 1, "group": "G03"}]}
    seen |= {target.act.split(":")[0] for target in fill(edit, menu, ordering(menu)).targets}
    assert seen == set(ACTS)  # 화면에 나오는 일의 종류와 검사기가 아는 종류가 같다

    screen, order = plan(menu)
    find(screen, act="open:M007").act = "open"
    find(screen, act="open:M021").label = " "
    result = check(screen, menu, order)
    assert ids(result) == {"C8"}
    assert [fail["got"] for fail in result["fails"]] == ["누르면 할 일을 알 수 없음('open')", "읽어 줄 이름이 없음"]


def test_c8_nothing_is_pointed_at_unless_the_spec_says_so(menu):
    order = ordering(menu)
    screen = fill(cards("M012", "M007"), menu, order)
    find(screen, act="open:M007").pointed = True
    result = check(screen, menu, order)
    assert "C8" in ids(result) and "설계서가 가리키지 않은 곳이 가리켜짐" in [fail["got"] for fail in result["fails"]]


# 설계서째로 검사하기


def test_check_spec_returns_the_format_problems_without_drawing(menu):
    bad = {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M012", "price": 1}]}
    result = check_spec(bad, menu, ordering(menu))
    assert result["pass"] is False and result["pages"] == 0 and result["table"] == []
    assert [fail["id"] for fail in result["fails"]] == ["S"] and result["fails"][0]["where"] == "parts[0] menu_card"
    assert "가격, 이름, 합계는 틀이 채우므로 적지 않음" in result["fails"][0]["got"]
    for garbage in (None, 3, "menu_list", [], {"screen": 1}, {"screen": "cart", "parts": "cart"}):
        broken = check_spec(garbage, menu, ordering(menu))
        assert broken["pass"] is False and all(fail["id"] == "S" for fail in broken["fails"])


def test_check_spec_looks_at_every_page(menu):
    order = sample_order(menu, full=True)
    result = check_spec(basic("cart", menu), menu, order)
    assert result["pass"] and result["pages"] == len(all_pages(basic("cart", menu), menu, order)) > 5
    got = {row["id"]: row["got"] for row in result["table"]}
    assert got["C5"] == "직원 호출, 처음으로, 취소, 합계, 알레르기 재료, 주문 내역, 결제 전 확인 있음"
    assert got["C6"] == f"금액 {len(order.lines) + result['pages'] + 1}개가 메뉴판, 주문과 같음"  # 줄마다, 쪽마다의 합계, 확인 줄의 합계


@pytest.mark.parametrize("seed", [3, 4, 20261223])
def test_random_specs_can_only_fail_on_fit_or_pointing(menu, seed):
    """형식을 통과한 설계서를 틀이 그리면, 화면에 다 들어간 것은 가리킨 곳(C8) 말고는 걸리지 않는다.

    글자 높이, 대비, 누를 곳의 크기, 표시, 금액(C1 C2 C3 C4 C6)은 설계서에 무엇을 쓰든 걸리지 않는다.
    잠긴 것(C5)은 화면이 넘쳐서(C7) 금액이 옆 메뉴의 칸까지 밀려났을 때만 함께 걸린다.
    """
    rng = random.Random(seed)
    passed = failed = 0
    seen: set[str] = set()
    for _ in range(400):
        spec, order = random_spec(rng, menu)
        if problems(spec, menu, order):
            continue
        if rng.random() < 0.5:
            spec["point_at"] = rng.choice(sorted(point_names(spec)))
        result = check_spec(spec, menu, order)
        assert ids(result) <= {"C5", "C7", "C8"}, (spec, result["fails"])
        if "C7" not in ids(result):
            assert ids(result) <= {"C8"}, (spec, result["fails"])
        seen |= ids(result)
        passed += result["pass"]
        failed += not result["pass"]
    assert passed > 60 and failed > 30 and {"C7", "C8"} <= seen, (passed, failed, seen)


def test_tampered_screens_never_crash_the_checker(menu):
    rng = random.Random(7)
    order = ordering(menu)
    caught = 0
    for _ in range(300):
        screen = fill(rng.choice([PLAN_EXAMPLE, basic("cart", menu), basic("menu_detail", menu, menu_id="M004")]), menu, order)
        for _ in range(rng.randint(1, 3)):
            item = rng.choice(screen.items)
            field = rng.choice(["x", "y", "w", "h", "size", "fg", "act", "amount", "text", "cls", "pointed", "key", "label"])
            setattr(item, field, {
                "x": rng.randint(-200, 2200), "y": rng.randint(-200, 1300), "w": rng.randint(0, 2500), "h": rng.randint(0, 1500),
                "size": rng.randint(0, 300), "fg": rng.choice(["ink", "paper", "nope", ""]), "act": rng.choice(["", "staff", "a:b:c:d:e", ":"]),
                "amount": rng.choice([None, ("price", "M012", 1), ("line", 99, 5), ("x",), "9000", ("share", "a", 1)]),
                "text": rng.choice(["", "9,000원", "가" * 80]), "cls": rng.choice(["", "row", "btn on", "bar", "zzz"]),
                "pointed": rng.random() < 0.5, "key": rng.choice(["", "M012", "line:x", "line:1"]), "label": rng.choice(["", "1원"]),
            }[field])
        result = check(screen, menu, order)
        assert set(result) == {"pass", "fails", "table"} and len(result["table"]) == 8
        caught += not result["pass"]
    assert caught > 200
