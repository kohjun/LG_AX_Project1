"""메뉴판 시험. 잘못된 자료는 읽을 때 걸리고, 모르는 조건은 조용히 넘어가지 않아야 한다."""

import json

import pytest

from core.menu import SEED, Menu, MenuError


@pytest.fixture
def menu():
    return Menu.from_file()


def seed():
    return json.loads(SEED.read_text(encoding="utf-8"))


def names(items):
    return [item.name_ko for item in items]


# 읽기


def test_seed_menu_loads(menu):
    assert len(menu) == 23
    stew = menu.get("M012")
    assert (stew.name_ko, stew.name_en, stew.price, stew.spicy) == ("된장찌개", "Soybean paste stew", 9000, 0)
    assert "지어낸 예시" in menu.note


def test_items_come_in_category_order(menu):
    assert names(menu.items())[:3] == ["김치찌개", "순두부찌개", "된장찌개"]
    assert names(menu.items())[-1] == "탄산음료"


def test_allergens_follow_the_list_order(menu):
    # 자료에는 알류, 쇠고기, 대두, 밀 순서로 적혀 있다
    assert menu.get("M005").allergens == ("알류", "대두", "밀", "쇠고기")


def test_same_data_gives_same_menu(menu):
    assert Menu(menu.to_dict()) == menu


def break_price(data):
    data["items"][0]["price"] = -1


def break_price_type(data):
    data["items"][0]["price"] = "11000"


def break_price_float(data):
    data["items"][0]["price"] = 11000.0


def break_spicy(data):
    data["items"][0]["spicy"] = 4


def break_allergen(data):
    data["items"][0]["allergens"] = ["계란"]


def break_category(data):
    data["items"][0]["category"] = "dessert"


def break_option(data):
    data["items"][0]["options"] = ["G99"]


def break_tag(data):
    data["items"][0]["tags"] = ["매운맛"]


def break_duplicate(data):
    data["items"][1]["id"] = data["items"][0]["id"]


def break_default(data):
    del data["option_groups"][0]["default"]


def break_extra(data):
    data["option_groups"][1]["choices"][1]["extra"] = -2000


def break_choice_allergen(data):
    data["option_groups"][3]["choices"][0]["allergens"] = ["치즈"]


def break_shape(data):
    del data["items"][0]["price"]


def break_empty(data):
    data["items"] = []


@pytest.mark.parametrize(
    "damage",
    [
        break_price, break_price_type, break_price_float, break_spicy, break_allergen, break_category, break_option,
        break_tag, break_duplicate, break_default, break_extra, break_choice_allergen, break_shape, break_empty,
    ],
)
def test_bad_data_is_refused(damage):
    data = seed()
    damage(data)
    with pytest.raises(MenuError):
        Menu(data)


# 찾기


def test_not_spicy(menu):
    found = names(menu.find(max_spicy=0))
    assert len(found) == 12
    assert {"된장찌개", "불고기덮밥", "계란말이"} <= set(found)
    assert "김치찌개" not in found


def test_sold_out_is_hidden_unless_asked(menu):
    assert "제육볶음" not in names(menu.find())
    assert "제육볶음" in names(menu.find(include_sold_out=True))


def test_without_allergens(menu):
    found = menu.find(without=["알류", "밀"])
    assert found
    assert all("알류" not in item.allergens and "밀" not in item.allergens for item in found)
    assert "된장찌개" in names(found) and "계란말이" not in names(found)


def test_unknown_allergen_name_is_not_ignored(menu):
    # "계란"은 목록의 이름이 아니다. 조용히 넘기면 계란이 든 메뉴를 그대로 권하게 된다
    with pytest.raises(MenuError):
        menu.find(without=["계란"])


def test_unknown_tag_and_category_are_not_ignored(menu):
    with pytest.raises(MenuError):
        menu.find(tags=["채식"])
    with pytest.raises(MenuError):
        menu.find(category="dessert")


def test_find_by_name(menu):
    assert names(menu.find(text="찌개")) == ["김치찌개", "순두부찌개", "된장찌개"]
    assert names(menu.find(text="된장 찌개")) == ["된장찌개"]
    assert names(menu.find(text="bulgogi")) == ["불고기덮밥", "불고기"]


def test_conditions_combine(menu):
    assert names(menu.find(category="stew", max_spicy=0, max_price=10000)) == ["된장찌개"]
    assert names(menu.find(tags=["아이"], category="side")) == ["고기만두", "계란말이"]
    assert names(menu.find(min_spicy=3)) == ["육개장"]


# 고치기


def test_owner_can_change_price_and_sold_out(menu):
    menu.set_price("M012", 9500)
    menu.set_sold_out("M012")
    assert menu.get("M012").price == 9500
    assert "된장찌개" not in names(menu.find())
    with pytest.raises(MenuError):
        menu.set_price("M012", -1)
    with pytest.raises(MenuError):
        menu.set_price("M999", 1000)
