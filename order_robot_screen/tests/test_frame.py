"""틀. 설계서에 무엇이 적혀 있든 잠긴 것이 들어가고, 화면의 금액은 메뉴판과 주문에서만 온다."""

import random

import pytest

from core.draw import COLORS, ICONS, html
from core.frame import BAR_H, EDGE, GAP, ROW_PAD, STRIP_PAD, fill, needed_locks
from core.layout import line_px
from core.menu import Menu
from core.money import won
from core.order import MAX_QTY, Order
from core.pay import DECLINED, VirtualPay
from core.spec import PARTS, SCREENS, SpecError, problems
from core.textsize import criteria, font_px
from tests.situations import all_pages, check_amounts, check_locks, check_sound, confirmed, ordering, paid, paying, random_spec
from tests.test_spec import PLAN_EXAMPLE, cards


@pytest.fixture()
def menu():
    return Menu.from_file()


def acts(screen) -> list[str]:
    return [target.act for target in screen.targets]


def words(screen) -> str:
    return " ".join(text.text for text in screen.texts)


# 계획서의 설계서


def test_plan_example_fits_on_one_page(menu):
    order = ordering(menu)
    screen = fill(PLAN_EXAMPLE, menu, order)
    check_sound(screen, menu, order)
    assert screen.pages == 1 and screen.scale == 1.5
    assert [act for act in acts(screen) if act.startswith("open:")] == ["open:M012", "open:M007", "open:M021"]
    assert [item.icon for item in screen.items if item.icon.startswith("cat-")] == ["cat-stew", "cat-rice", "cat-side"]


def test_three_rows_under_a_two_line_say_is_the_limit_of_text_scale():
    """기준표에 적은 말을 계산으로 확인한다. 1.5배까지는 세 줄이 들어가고 1.6배는 안 들어간다."""
    rules = criteria()
    say = 2 * line_px(font_px(1.0)) + 2 * STRIP_PAD
    room = rules["screen"]["height_px"] - BAR_H - 2 * EDGE - say

    def rows(scale: float) -> int:
        return (room + GAP) // (line_px(font_px(scale)) + 2 * ROW_PAD + GAP)

    assert rules["text_scale"]["max"] == 1.5
    assert rows(1.5) == 3 and rows(1.6) == 2


def test_prices_come_from_the_menu(menu):
    order = ordering(menu)
    screen = fill(PLAN_EXAMPLE, menu, order)
    prices = {what: value for kind, what, value in screen.amounts if kind == "price"}
    assert prices == {"M012": 9000, "M007": 11000, "M021": 8000}
    menu.set_price("M012", 9500)  # 메뉴판이 바뀌면 같은 설계서가 새 가격을 보여 준다
    assert "9,500원" in words(fill(PLAN_EXAMPLE, menu, order))


def test_broken_spec_is_refused_before_drawing(menu):
    with pytest.raises(SpecError) as error:
        fill({"screen": "menu_list", "parts": [{"part": "price_tag"}], "total": 100}, menu, ordering(menu))
    assert len(error.value.problems) == 3  # 모르는 칸, 목록에 없는 부품, 꼭 있어야 하는 부품이 없음


def test_fill_does_not_change_the_spec_or_the_order(menu):
    order = ordering(menu)
    before, spec = order.to_dict(), {**PLAN_EXAMPLE, "parts": [dict(part) for part in PLAN_EXAMPLE["parts"]]}
    fill(spec, menu, order)
    assert order.to_dict() == before and spec == PLAN_EXAMPLE


# 잠긴 줄


def test_locked_bar_follows_the_order_state(menu):
    spec = {"screen": "face", "parts": [{"part": "face"}]}
    assert acts(fill(spec, menu, None)) == ["staff"]
    assert acts(fill(spec, menu, ordering(menu))) == ["home", "cancel", "staff", "cart"]
    assert acts(fill(spec, menu, paying(menu))) == ["cancel", "staff"]
    assert acts(fill(spec, menu, paid(menu))) == ["staff"]
    cancelled = ordering(menu)
    cancelled.cancel()
    assert acts(fill(spec, menu, cancelled)) == ["staff"]


def test_locked_bar_is_the_same_whatever_the_spec_says(menu):
    order = ordering(menu)

    def bar(spec):
        items = fill(spec, menu, order).items
        start = next(i for i, item in enumerate(items) if item.cls == "bar")  # 잠긴 줄은 맨 나중에 놓는다
        return [(item.kind, item.x, item.y, item.w, item.h, item.text, item.act) for item in items[start:]]

    one = bar(cards("M012"))
    assert one == bar(PLAN_EXAMPLE)
    assert one == bar({"screen": "ask", "parts": [{"part": "ask", "question": "매운 것도 괜찮으세요?", "answers": ["네", "아니요"]}]})
    assert one == bar({"screen": "cart", "say": "담은 것을 봐 주세요.", "style": {"text_scale": 1.5, "lang": "ko"}, "parts": [{"part": "cart"}]})


def test_total_in_the_bar_is_the_order_total(menu):
    order = ordering(menu)
    screen = fill(cards("M012"), menu, order)
    assert ("total", "", order.total()) in screen.amounts
    assert won(order.total()) in words(screen)
    order.add_item("M022")
    assert won(order.total()) in words(fill(cards("M012"), menu, order))


def test_bar_drops_the_word_when_the_total_is_long(menu):
    order = Order(menu, table=1)
    for item in menu.find(max_price=20000):
        order.add_item(item.id, MAX_QTY)
    assert order.total() >= 1_000_000
    screen = fill(cards("M012", style={"lang": "en"}), menu, order)
    check_sound(screen, menu, order)
    assert won(order.total(), "en") in words(screen)


def test_needed_locks(menu):
    cart = {"screen": "cart", "parts": [{"part": "cart"}]}
    assert needed_locks(cart, ordering(menu)) == {"staff", "home", "cancel", "total", "confirm"}
    assert needed_locks(cart, ordering(menu), last_page=False) == {"staff", "home", "cancel", "total"}
    assert needed_locks(cart, Order(menu, 1)) == {"staff", "home", "cancel", "total"}
    assert needed_locks({"screen": "face", "parts": [{"part": "face"}]}, None) == {"staff"}


# 메뉴


def test_every_menu_appears_once_across_the_pages(menu):
    order = ordering(menu)
    spec = cards(*[item.id for item in menu.items()], style={"per_page": 4})
    pages = all_pages(spec, menu, order)
    shown = [item.key for page in pages for item in page.items if item.where.startswith("menu_card") and item.kind in ("button", "box")]
    assert shown == [item.id for item in menu.items()]
    for page in pages:
        check_sound(page, menu, order)
        assert sum(1 for item in page.items if item.where.startswith("menu_card") and item.kind in ("button", "box")) <= 4
    assert "page:1" in acts(pages[0]) and "page:0" not in acts(pages[0])
    assert acts(pages[-1]).count(f"page:{len(pages) - 2}") == 1 and f"page:{len(pages)}" not in acts(pages[-1])


def test_page_number_is_kept_inside_the_range(menu):
    spec = cards(*[item.id for item in menu.items()])
    assert fill(spec, menu, ordering(menu), page=99).page == fill(spec, menu, ordering(menu)).pages - 1
    assert fill(spec, menu, ordering(menu), page=-3).page == 0


def test_no_pager_when_everything_fits(menu):
    screen = fill(cards("M012", "M007", "M021") | {"parts": cards("M012", "M007", "M021")["parts"] + [{"part": "pager"}]},
                  menu, ordering(menu))
    assert screen.pages == 1 and not any(act.startswith("page:") for act in acts(screen))


def test_sold_out_menu_shows_its_price_but_cannot_be_pressed(menu):
    order = ordering(menu)
    screen = fill(cards("M001", "M012"), menu, order)
    check_sound(screen, menu, order)
    assert "open:M001" not in acts(screen) and "open:M012" in acts(screen)
    assert "품절" in words(screen) and ("price", "M001", 11000) in screen.amounts
    detail = fill({"screen": "menu_detail", "parts": [{"part": "menu_detail", "menu_id": "M001"}]}, menu, order)
    assert "add:M001" not in acts(detail) and "품절" in words(detail)


def test_spicy_menu_has_peppers_and_a_spoken_label(menu):
    screen = fill(cards("M014", "M012"), menu, ordering(menu))
    assert sum(1 for item in screen.items if item.icon == "pepper") == 3
    assert "아주 매움" in screen.target("open:M014").label
    assert "매움" not in screen.target("open:M012").label


def test_detail_always_shows_allergens(menu):
    order = ordering(menu)
    for item in menu.items():
        screen = fill({"screen": "menu_detail", "parts": [{"part": "menu_detail", "menu_id": item.id}]}, menu, order)
        line = " ".join(text.text for text in screen.texts if text.lock == "allergens")
        assert line.startswith("알레르기 재료:")
        for name in item.allergens:
            assert name in line
        if not item.allergens:
            assert "표시할 것 없음" in line


def test_detail_tells_what_options_add(menu):
    screen = fill({"screen": "menu_detail", "parts": [{"part": "menu_detail", "menu_id": "M004"}]}, menu, ordering(menu))
    line = " ".join(text.text for text in screen.texts if text.lock == "allergens")
    assert "고르면 더해짐: 알류, 우유" in line


def test_compare_shows_price_and_allergens_for_each(menu):
    order = ordering(menu)
    screen = fill({"screen": "menu_list", "parts": [{"part": "compare", "menu_ids": ["M012", "M010"]}]}, menu, order)
    check_sound(screen, menu, order)
    assert {what for kind, what, _ in screen.amounts if kind == "price"} == {"M012", "M010"}
    assert sum(1 for text in screen.texts if text.text.startswith("알레르기 재료:")) == 2


def test_pictures_fall_back_for_an_unknown_category(menu):
    menu.categories["dessert"] = {"id": "dessert", "ko": "후식", "en": "Dessert"}
    screen = fill(cards("M012", style={"pictures": True}), menu, ordering(menu))
    assert "cat-stew" in ICONS and "cat-dessert" not in ICONS
    assert "<svg" in html(screen)


# 가리키기


def test_point_at_marks_one_target(menu):
    screen = fill(PLAN_EXAMPLE, menu, ordering(menu))
    assert [target.key for target in screen.targets if target.pointed] == ["M012"]
    assert [item.icon for item in screen.items if item.icon == "point"] == ["point"]
    row = screen.target("open:M012")
    assert all(text.bg == "point" for text in screen.texts if text.owner == screen.items.index(row))


def test_pointed_dark_button_gets_dark_text(menu):
    order = ordering(menu)
    plain = fill({"screen": "cart", "parts": [{"part": "cart"}]}, menu, order, page=9)
    pointed = fill({"screen": "cart", "parts": [{"part": "cart"}], "point_at": "confirm"}, menu, order, page=9)

    def label(screen):
        button = screen.target("confirm")
        return next(text for text in screen.texts if text.owner == screen.items.index(button))

    assert (label(plain).fg, label(plain).bg) == ("onfill", "ink")
    assert (label(pointed).fg, label(pointed).bg) == ("ink", "point")


# 주문 내역과 결제


def test_cart_lists_every_line_and_confirms_only_on_the_last_page(menu):
    order = ordering(menu)
    for menu_id in ("M010", "M015", "M022", "M023"):
        order.add_item(menu_id)
    pages = all_pages({"screen": "cart", "parts": [{"part": "cart"}]}, menu, order)
    assert len(pages) > 1
    lines = [what for page in pages for kind, what, _ in page.amounts if kind == "line"]
    assert lines == [line.line_id for line in order.lines]
    for page in pages:
        check_sound(page, menu, order)
        assert ("confirm" in acts(page)) == (page.page == page.pages - 1)  # 끝까지 넘겨야 확인할 수 있다
        assert ("total", "", order.total()) in page.amounts  # 합계는 잠긴 줄에 늘 있다
    union = " ".join(text.text for page in pages for text in page.texts if text.lock == "allergens")
    assert union.startswith("알레르기 재료:")
    for line in order.lines:
        for name in order.line_allergens(line):
            assert name in union
    order_of = [item.lock for page in pages for item in page.items if item.lock in ("lines", "allergens", "confirm")]
    assert order_of == sorted(order_of, key=["lines", "allergens", "confirm"].index)  # 내역, 알레르기, 확인의 차례


def test_empty_cart_has_no_confirm_button(menu):
    order = Order(menu, table=2)
    screen = fill({"screen": "cart", "parts": [{"part": "cart"}]}, menu, order)
    check_sound(screen, menu, order)
    assert "confirm" not in acts(screen) and "아직 담은 것이 없어요." in words(screen)


def test_cart_line_shows_options_and_its_own_total(menu):
    order = ordering(menu)
    screen = fill({"screen": "cart", "style": {"per_page": 1}, "parts": [{"part": "cart"}]}, menu, order)
    first = order.lines[0]
    assert "된장찌개 2개" in words(screen) and "공깃밥" in words(screen)
    assert ("line", first.line_id, 20000) in screen.amounts
    assert f"edit:{first.line_id}" in acts(screen)


def test_qty_buttons_stop_at_the_limits(menu):
    order = Order(menu, table=1)
    one = order.add_item("M012")
    many = order.add_item("M007", MAX_QTY)
    spec = {"screen": "cart", "parts": [{"part": "qty", "line_id": one.line_id}, {"part": "qty", "line_id": many.line_id}]}
    screen = fill(spec, menu, order)
    check_sound(screen, menu, order)
    assert f"qty:{one.line_id}:2" in acts(screen) and f"qty:{one.line_id}:0" not in acts(screen)
    assert f"qty:{many.line_id}:{MAX_QTY - 1}" in acts(screen) and f"qty:{many.line_id}:{MAX_QTY + 1}" not in acts(screen)
    assert {f"remove:{one.line_id}", f"remove:{many.line_id}"} <= set(acts(screen))


def test_option_picker_marks_the_choice_and_shows_the_extra(menu):
    order = ordering(menu)
    line = order.lines[0]  # 된장찌개, 공깃밥을 고름
    screen = fill({"screen": "cart", "parts": [{"part": "option_picker", "line_id": line.line_id, "group": "G03"}]}, menu, order)
    check_sound(screen, menu, order)
    assert ("extra", "G03:rice", 1000) in screen.amounts and ("extra", "G03:egg", 1000) in screen.amounts
    picked = screen.target(f"option:{line.line_id}:G03:rice")
    other = screen.target(f"option:{line.line_id}:G03:egg")
    assert "고름" in picked.label and "고름" not in other.label
    assert sum(1 for item in screen.items if item.icon == "check") == 1  # 색만이 아니라 표시로도 알린다


def test_pay_screens_show_the_amount_due(menu):
    order = confirmed(menu)
    methods = {"screen": "pay_methods", "parts": [{"part": "pay_methods"}, {"part": "split"}]}
    screen = fill(methods, menu, order)
    check_sound(screen, menu, order)
    assert {"pay:card", "pay:mobile", "split:1", "split:2", "split:3", "split:4"} <= set(acts(screen))
    assert "낼 돈" in words(screen)

    order.start_pay(3)
    screen = fill(methods, menu, order)
    check_sound(screen, menu, order)
    assert ("share", 0, order.shares[0]) in screen.amounts and "3명 가운데 1번째" in words(screen)
    assert "고름" in screen.target("split:3").label

    gateway = VirtualPay(script=[DECLINED])
    order.pay(gateway, "card")  # 거절되면 같은 몫을 다시 낸다
    assert ("share", 0, order.shares[0]) in fill(methods, menu, order).amounts
    order.pay(gateway, "card")
    screen = fill(methods, menu, order)
    assert ("share", 1, order.shares[1]) in screen.amounts
    assert not any(act.startswith("split:") for act in acts(screen)) and "2명 남음" in words(screen)

    wait = fill({"screen": "pay_wait", "parts": [{"part": "pay_wait", "method": "mobile"}]}, menu, order)
    check_sound(wait, menu, order)
    assert "휴대폰을 결제기에 대 주세요." in words(wait) and ("share", 1, order.shares[1]) in wait.amounts


def test_receipt_lists_lines_and_approved_payments(menu):
    order = paid(menu)
    pages = all_pages({"screen": "receipt", "parts": [{"part": "receipt"}]}, menu, order)
    amounts = [amount for page in pages for amount in page.amounts]
    for line in order.lines:
        assert ("line", line.line_id, order.line_total(line)) in amounts
    assert [value for kind, _, value in amounts if kind == "payment"] == list(order.shares)
    assert "V000001" in " ".join(words(page) for page in pages)
    for page in pages:
        check_sound(page, menu, order)
        assert not any(act.startswith(("edit:", "confirm", "pay:")) for act in acts(page))


# 건네는 말과 넘침


def test_blanks_in_free_text_are_filled_from_the_order(menu):
    order = ordering(menu)
    spec = {"screen": "ask", "say": "{table}번 테이블, 모두 {count}개 {total}이에요.",
            "parts": [{"part": "ask", "question": "남은 돈은 {remaining}이에요. 결제할까요?", "answers": ["네", "아니요"]}]}
    screen = fill(spec, menu, order)
    assert screen.say == f"3번 테이블, 모두 4개 {won(order.total())}이에요."
    assert f"남은 돈은 {won(order.total())}이에요." in words(screen)
    assert sorted(screen.said) == [("remaining", "", order.total()), ("total", "", order.total())]
    check_amounts(screen, menu, order)


def test_long_say_is_reported_as_too_long(menu):
    spec = cards("M012", say="안 매운 메뉴를 찾으셨네요. 된장찌개와 불고기덮밥과 계란말이가 있는데 천천히 보시고 드시고 싶은 것을 눌러 주세요.")
    screen = fill(spec, menu, ordering(menu))
    assert any("건네는 말" in reason for reason in screen.short)


def test_too_much_for_one_screen_is_reported(menu):
    spec = {"screen": "menu_list", "style": {"text_scale": 1.5}, "say": "세 가지를 견줘 볼게요. 어느 것이 좋으세요?",
            "parts": [{"part": "compare", "menu_ids": ["M004", "M009", "M016"]}]}
    screen = fill(spec, menu, ordering(menu))
    assert screen.short != []
    check_locks(screen)  # 넘쳐도 잠긴 것은 빠지지 않는다


def test_face_screen(menu):
    for mood in ("idle", "moving", "happy"):
        screen = fill({"screen": "face", "parts": [{"part": "face", "mood": mood}]}, menu, None)
        check_sound(screen, menu, None)
        assert any(item.icon == f"eyes-{mood}" for item in screen.items) and f"eyes-{mood}" in ICONS
    hello = fill({"screen": "face", "say": "곧 갈게요.", "parts": [{"part": "face"}, {"part": "notice", "text": "잠시만 기다려 주세요."}]}, menu, None)
    check_sound(hello, menu, None)
    assert all(text.fg == "onface" and text.bg == "face" for text in hello.texts if text.y < hello.height - BAR_H)


def test_english_screen(menu):
    order = ordering(menu)
    screen = fill(cards("M012", "M014", style={"lang": "en"}, say="Here are two stews."), menu, order)
    check_sound(screen, menu, order)
    assert "Soybean paste stew" in words(screen) or "Soybean Paste Stew" in words(screen)
    assert "₩9,000" in words(screen) and "Home" in words(screen) and "원" not in words(screen)


# 그리기


def test_html_has_every_text_and_every_target(menu):
    order = ordering(menu)
    screen = fill(PLAN_EXAMPLE, menu, order)
    page = html(screen)
    assert page.startswith("<!doctype html>") and '<html lang="ko">' in page
    for text in screen.texts:
        assert f">{text.text}</div>" in page
    assert page.count("<button") == len(screen.targets)
    for target in screen.targets:
        assert f'data-act="{target.act}"' in page
    assert "width:1920px;height:1080px" in page and "http" not in page.replace("http://www.w3.org", "")


def test_html_escapes_free_text(menu):
    spec = cards("M012", say='<script>alert("x")</script> & 메뉴')
    page = html(fill(spec, menu, ordering(menu)))
    assert "<script>alert" not in page and "&lt;script&gt;" in page


def test_every_color_and_icon_used_is_defined(menu):
    order = ordering(menu)
    for spec in (PLAN_EXAMPLE, {"screen": "cart", "parts": [{"part": "cart"}]}):
        for item in fill(spec, menu, order).items:
            if item.kind in ("text", "icon"):
                assert item.fg in COLORS and item.bg in COLORS, item
            if item.kind == "icon":
                assert item.icon in ICONS, item


# 무작위 설계서


def test_random_specs_keep_the_locks_and_the_amounts(menu):
    """통과한 설계서는 어떤 것이든 잠긴 것이 들어가고, 금액이 메뉴판과 주문에 맞는다."""
    rng = random.Random(20261223)
    drawn = refused = 0
    for _ in range(600):
        spec, order = random_spec(rng, menu)
        if problems(spec, menu, order):
            refused += 1
            with pytest.raises(SpecError):
                fill(spec, menu, order)
            continue
        drawn += 1
        for screen in all_pages(spec, menu, order):
            check_locks(screen)
            check_amounts(screen, menu, order)
            assert all(text.size >= font_px(1.0) for text in screen.texts)
            assert html(screen)
    assert drawn > 150 and refused > 150, (drawn, refused)
    assert set(PARTS) == set().union(*(allowed for allowed, _ in SCREENS.values()))
