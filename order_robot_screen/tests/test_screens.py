"""기본 화면 8장. 어떤 메뉴, 어떤 주문에서도 넘치지 않아야 마지막에 기댈 수 있다."""

import json

import pytest

from core.frame import fill
from core.menu import Menu
from core.order import Order
from core.screens import FOLDER, KINDS, basic, edit
from core.spec import _MONEY, problems
from tests.situations import all_pages, check_sound, ordering, situation


@pytest.fixture(scope="module")
def menu():
    return Menu.from_file()


def test_there_is_one_file_for_each_screen():
    assert sorted(path.stem for path in FOLDER.glob("*.json")) == sorted(KINDS)
    assert len(KINDS) == 8


def test_files_carry_no_amounts():
    for path in FOLDER.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert not any(word in text for word in ("price", "total", "₩")) and not _MONEY.search(text), path.name
        assert json.loads(text)["screen"] == path.stem


@pytest.mark.parametrize("lang", ["ko", "en"])
@pytest.mark.parametrize("kind", KINDS)
def test_basic_screen_passes_and_fits(menu, kind, lang):
    order, given = situation(kind, menu)
    spec = basic(kind, menu, lang=lang, **given)
    assert problems(spec, menu, order) == []
    assert spec["style"]["lang"] == lang
    for screen in all_pages(spec, menu, order):
        check_sound(screen, menu, order)


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_detail_fits_for_every_menu(menu, lang):
    order = ordering(menu)
    for item in menu.items():
        screen = fill(basic("menu_detail", menu, lang=lang, menu_id=item.id), menu, order)
        check_sound(screen, menu, order)


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_menu_list_shows_the_whole_menu(menu, lang):
    order = Order(menu, table=1)
    pages = all_pages(basic("menu_list", menu, lang=lang), menu, order)
    shown = [what for page in pages for kind, what, _ in page.amounts if kind == "price"]
    assert shown == [item.id for item in menu.items()]


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_cart_fits_with_a_full_table(menu, lang):
    """선택 사항을 잔뜩 붙인 줄이 많아도 주문 내역은 쪽을 넘겨 가며 다 보여 준다."""
    order = Order(menu, table=1)
    for item in menu.find():
        options = {}
        for group_id in item.options:
            group = menu.group(group_id)
            options[group_id] = group.choices[-1].id if group.kind == "one" else [choice.id for choice in group.choices]
        order.add_item(item.id, 3, options)
    pages = all_pages(basic("cart", menu, lang=lang), menu, order)
    for page in pages:
        check_sound(page, menu, order)
    assert [what for page in pages for kind, what, _ in page.amounts if kind == "line"] == [line.line_id for line in order.lines]


def test_basic_needs_what_the_screen_needs(menu):
    with pytest.raises(ValueError):
        basic("menu_detail", menu)
    with pytest.raises(ValueError):
        basic("pay_wait", menu)
    with pytest.raises(ValueError):
        basic("coupon", menu)


def test_basic_does_not_share_state(menu):
    first = basic("menu_list", menu)
    first["parts"].clear()
    assert len(basic("menu_list", menu)["parts"]) == len(menu) + 1


# 담은 것 한 줄을 고치는 화면


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_edit_screen_has_every_option_of_every_menu(menu, lang):
    """선택 사항이 셋인 메뉴도, 영어로 길어져도, 쪽을 넘기면 모두 누를 수 있다."""
    for item in menu.items():
        if item.sold_out:
            continue
        order = Order(menu, table=1)
        line = order.add_item(item.id)
        spec = edit(menu, order, line.line_id, lang=lang)
        assert problems(spec, menu, order) == []
        pages = all_pages(spec, menu, order)
        for screen in pages:
            check_sound(screen, menu, order)
        acts = {target.act for screen in pages for target in screen.targets}
        wanted = {f"option:{line.line_id}:{group_id}:{choice.id}"
                  for group_id in item.options for choice in menu.group(group_id).choices}
        assert wanted <= acts and f"remove:{line.line_id}" in acts and f"qty:{line.line_id}:2" in acts
        assert all(screen.target(f"remove:{line.line_id}") for screen in pages)  # 개수 줄은 어느 쪽에나 있다


def test_option_pickers_do_not_page_beside_the_cart_list(menu):
    """주문 내역과 함께 놓이면 내역만 쪽을 넘긴다. 확인 버튼이 마지막 쪽에서 밀려나지 않는다."""
    order = ordering(menu)
    line = order.lines[-1]
    spec = {"screen": "cart", "parts": [{"part": "cart"}] + [
        {"part": "option_picker", "line_id": line.line_id, "group": group} for group in menu.get(line.menu_id).options]}
    pages = all_pages(spec, menu, order)
    assert pages[-1].target("confirm") is not None
    assert all(screen.target(f"option:{line.line_id}:G04:cheese") for screen in pages)
