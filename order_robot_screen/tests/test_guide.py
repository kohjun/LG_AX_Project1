"""지시문의 시험. 지시문은 메뉴판과 설계서의 형식을 그대로 옮기고, AI의 답은 모양을 확인한 뒤에만 쓴다."""

import json

import pytest

from core.menu import Menu
from core.spec import PARTS
from core.table import Table, Tools
from maker.guide import DISPLAYS, MAX_STEPS, TOOLS, PlanError, guide, menu_text, plan, question, state_text, trouble_text


@pytest.fixture(scope="module")
def menu():
    return Menu.from_file()


def test_the_guide_lists_every_menu_with_what_the_ai_needs(menu):
    text = guide(menu.to_dict())
    for item in menu.items():
        assert item.id in text and item.name_ko in text
    assert "M001 품절" in text and "M002 품절" not in text
    for group in menu.to_dict()["option_groups"]:
        assert group["id"] in text and all(choice["id"] in text for choice in group["choices"])
    assert "알류" in text and "국물" in text


def test_the_guide_follows_the_menu(menu):
    other = Menu(menu.to_dict())
    other.set_sold_out("M005", True)
    assert "M005 품절" in menu_text(other.to_dict()) and "M005 품절" not in menu_text(menu.to_dict())


def test_the_tools_in_the_guide_are_real_tools_and_none_touches_money(menu):
    text = guide(menu.to_dict())
    for name, (must, may, _) in TOOLS.items():
        assert name in Tools.NAMES and f"- {name}:" in text
        assert not {"price", "total", "amount", "discount"} & set(must + may)
    assert not {"confirm", "pay", "present", "check", "state", "menu"} & set(TOOLS)  # 확인과 결제는 AI에게 없다
    assert set(DISPLAYS) <= set(TOOLS)


def test_the_parts_in_the_guide_are_the_ones_in_the_spec(menu):
    text = guide(menu.to_dict())
    for kind in ("menu_card", "menu_detail", "compare", "cart", "qty", "option_picker", "ask", "notice"):
        assert f'"part": "{kind}"' in text and kind in PARTS
    for kind in ("pay_methods", "pay_wait", "receipt", "split"):  # 결제 화면은 코드가 띄운다
        assert f'"part": "{kind}"' not in text


def test_the_question_carries_the_state_and_the_words(menu):
    table = Table(menu, number=2)
    table.start()
    table.order.add_item("M012", 2, {"G03": ["rice"]})
    table.tools.set_style(text_scale=1.3)
    text = question(table.state(), "이거 하나 빼 주세요", ['손님: "된장찌개 둘" → 로봇: 담음'], None)
    assert "줄 1: M012 된장찌개 2개" in text and '"G03": ["rice"]' in text and '"text_scale": 1.3' in text
    assert '"이거 하나 빼 주세요"' in text and "앞서 오간 말" in text and "담음" in text
    assert "원" not in state_text(table.state())  # 금액은 건네지 않는다
    assert "담은 것: 없음" in state_text(Table(menu).state())


def test_trouble_says_what_worked_and_what_did_not():
    text = trouble_text(["add_item M005 → 줄 1"], ["show: 검사 C7 건네는 말: 3줄"], 2)
    assert "됨: add_item M005" in text and "안 됨: show" in text and "2번 더" in text
    assert "더 낼 수 없다" in trouble_text([], ["show: 걸림"], 0)
    assert trouble_text([], ["a"], 1, 1) != trouble_text([], ["a"], 1, 2)  # 받아 둔 답이 같은 실패를 되풀이하지 않게


GOOD = {"steps": [{"tool": "add_item", "menu_id": "M005", "qty": 2}, {"tool": "say", "text": "담았어요."}]}


@pytest.mark.parametrize("answer", [
    json.dumps(GOOD, ensure_ascii=False),
    "```json\n" + json.dumps(GOOD, ensure_ascii=False) + "\n```",
    "계획입니다.\n" + json.dumps(GOOD, ensure_ascii=False) + "\n이상입니다.",
    json.dumps(GOOD, ensure_ascii=False)[:-1],  # 마지막 괄호를 빠뜨림
    json.dumps(GOOD, ensure_ascii=False)[:-2],
    "```json\n" + json.dumps(GOOD, ensure_ascii=False)[:-1] + "\n```",
])
def test_a_plan_is_read_even_when_it_comes_wrapped_or_unclosed(answer):
    assert plan(answer) == GOOD["steps"]


def test_a_closing_bracket_dropped_in_the_middle_is_filled_in():
    """K-EXAONE이 실제로 보낸 꼴. 단계를 닫는 } 하나가 빠졌다."""
    answer = '{"steps":[{"tool":"show","spec":{"screen":"menu_list","parts":[{"part":"menu_card","menu_id":"M003"}]}]}'
    assert plan(answer) == [{"tool": "show", "spec": {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M003"}]}}]
    assert plan('{"steps": [{"tool": "say", "text": "네."}]}]}') == [{"tool": "say", "text": "네."}]  # 남는 괄호는 버린다


def test_brackets_inside_text_are_not_counted():
    answer = '{"steps": [{"tool": "say", "text": "괄호 ] } \\" 도 글이에요"}'
    assert plan(answer) == [{"tool": "say", "text": '괄호 ] } " 도 글이에요'}]


@pytest.mark.parametrize("answer, why", [
    ("알겠습니다.", "JSON 객체가 없음"),
    ("{steps: [}", "읽을 수 없음"),
    ("[1, 2]", "JSON 객체가 없음"),
    ('{"plan": []}', "steps"),
    ('{"steps": []}', "steps"),
    ('{"steps": "show"}', "steps"),
    ('{"steps": [{"tool": "confirm"}]}', "모르는 도구 'confirm'"),
    ('{"steps": [{"tool": "pay", "method": "card"}]}', "모르는 도구 'pay'"),
    ('{"steps": ["show"]}', "모르는 도구"),
    ('{"steps": [{"tool": "add_item"}]}', "menu_id 칸이 없음"),
    ('{"steps": [{"tool": "add_item", "menu_id": "M005", "price": 0}]}', "모르는 칸 price"),
    ('{"steps": [{"tool": "set_style", "total": 0}]}', "모르는 칸 total"),
    (json.dumps({"steps": [{"tool": "call_staff"}] * (MAX_STEPS + 1)}), f"{MAX_STEPS}개까지"),
    (None, "JSON 객체가 없음"),
])
def test_a_wrong_plan_is_refused_with_the_reason(answer, why):
    with pytest.raises(PlanError) as error:
        plan(answer)
    assert why in str(error.value)


def test_every_problem_in_a_plan_is_reported_at_once():
    with pytest.raises(PlanError) as error:
        plan('{"steps": [{"tool": "fly"}, {"tool": "set_qty", "line_id": 1}, {"tool": "show", "spec": {}, "price": 1}]}')
    assert len(error.value.problems) == 3
