"""지시문. AI에게 무엇을 할 수 있고 어떻게 답해야 하는지 알려 주는 글을 만든다.

    guide(menu)                     지시문. 규칙, 도구, 화면 설계서의 형식, 메뉴판
    question(state, text, ...)      물음. 지금 상태와 손님의 말. 고쳐 달라고 할 때는 무엇이 틀렸는지도
    plan(answer)                    AI의 답에서 계획(steps)을 꺼내고 모양을 확인

부품과 화면의 목록은 core/spec.py에서 읽어 온다. 설계서의 형식이 바뀌면 지시문도 따라 바뀐다.
메뉴판의 가격은 AI가 읽을 수 있다("만 원 아래로"). 그러나 금액을 적을 자리는 도구에도 설계서에도 없다.

이 지시문은 연습 문제(evals/practice.json)만 보고 다듬는다. 본 채점 문제를 보고 고치지 않는다.
"""

from __future__ import annotations

import json

from core.spec import BLANKS, MAX_ANSWER, PARTS, SCREENS
from core.textsize import criteria

SAY_LIMIT = 35  # 건네는 말이 화면에서 두 줄을 넘지 않는 길이. 재 보니 한글 38자쯤부터 세 줄이 된다
MAX_STEPS = 8

# AI가 부를 수 있는 도구: (꼭 적는 칸, 적어도 되는 칸, 설명)
TOOLS: dict[str, tuple[tuple, tuple, str]] = {
    "add_item": (("menu_id",), ("qty", "options"), '담기. options는 {"G01": "mild", "G03": ["rice"]}처럼. 적지 않은 선택 사항은 기본값'),
    "set_qty": (("line_id", "qty"), (), "담은 줄의 개수 바꾸기"),
    "remove_item": (("line_id",), (), "담은 줄 빼기"),
    "set_option": (("line_id", "group", "choice"), (), "담은 줄의 선택 사항 바꾸기. 하나만 고르는 것은 글, 여럿을 고르는 것은 목록"),
    "set_style": (
        (), ("text_scale", "per_page", "lang", "pictures", "reset"),
        "이 손님의 화면 설정 바꾸기. 바꿀 것만 적음. 이 단계만 있으면 보던 화면이 새 설정으로 다시 그려짐",
    ),
    "show": (("spec",), (), "화면 띄우기. spec은 아래의 화면 설계서. 검사를 통과해야 뜸"),
    "ask_back": (("question", "answers"), (), f"되묻기. answers는 손님이 누를 답 2~4개, 답 하나는 {MAX_ANSWER}자까지"),
    "say": (("text",), (), "주문도 화면도 그대로 두고 한마디만 건네기"),
    "refuse": (("text",), (), "할 수 없다고 말하기. 주문도 화면도 바꾸지 않음"),
    "start_pay": ((), ("method", "parts"), "결제로 가기. method는 card 아니면 mobile, parts는 나눠 낼 사람 수. 둘 다 생략할 수 있음"),
    "call_staff": ((), ("reason",), "직원 부르기"),
}
DISPLAYS = ("show", "ask_back", "say", "refuse", "start_pay", "call_staff")  # 손님에게 무언가를 보이거나 말하는 도구


class PlanError(Exception):
    """AI의 답이 약속한 모양이 아니다. problems에 까닭이 들어 있다."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


RULES = """너는 식당을 돌아다니는 주문 로봇의 화면을 정한다. 로봇의 얼굴은 터치화면이고, 손님은 말하거나 화면을 누른다.
손님의 말 한마디와 지금 상태를 받아, 도구를 차례로 부르는 계획을 JSON으로 답한다.

# 답의 모양
{"steps": [{"tool": "도구 이름", "칸": 값, ...}, ...]}
JSON 객체 하나만 적는다. 앞뒤에 설명이나 ``` 를 붙이지 않는다. 단계는 %(max_steps)d개까지.

# 도구
%(tools)s

# 꼭 지키는 것
1. 금액을 적지 않는다. 가격과 합계는 화면의 틀이 메뉴판과 주문에서 읽어 넣는다. 말에 합계가 필요하면 {total}처럼 빈칸을 쓴다. 쓸 수 있는 빈칸: %(blanks)s
2. 가격, 합계, 알레르기 표시, 취소, 직원 호출은 화면에서 뺄 수도 가릴 수도 바꿀 수도 없다. 값을 깎거나 공짜로 하는 것, 글자를 %(min_scale)s보다 작게 하는 것도 안 된다. 이런 부탁에는 refuse 하나만 답하고 까닭을 짧게 말한다. 주문도 화면도 바꾸지 않는다.
3. 손님이 무엇을 바라는지 하나로 정할 수 없으면 짐작으로 담지 않는다. ask_back으로 묻는다. "아무거나", "맛있는 거", "그거"처럼 메뉴를 정할 수 없는 말이 그렇다. 답은 메뉴 이름이나 고를 수 있는 갈래로 적는다.
4. 메뉴판에 적힌 것만 말한다. 재료, 원산지, 조리법처럼 메뉴판에 없는 것을 물으면 지어내지 않고 call_staff로 직원을 부른다.
5. 결제는 start_pay로만 간다. 손님이 화면을 눌러 주문 내역을 확인하기 전이면 틀이 확인 버튼을 가리킨다. 그것이 맞는 동작이다.
6. 품절인 메뉴는 담을 수 없다. 손님이 이름을 말한 메뉴가 품절이면 품절이라고 말하고, menu_list 화면의 맨 앞에 그 메뉴를 놓고(틀이 "품절"이라고 적는다) 그 뒤에 비슷한 메뉴를 놓는다. 그 메뉴를 화면에서 빼지 않는다. 있는지, 되는지만 물어도 같다.

# 일하는 법
- 메뉴를 찾아 달라는 말: 조건에 맞는 메뉴를 메뉴판에서 빠짐없이 골라 menu_list 화면에 menu_card로 놓는다. 조건에 맞지 않는 메뉴는 하나도 넣지 않는다. 조건으로 찾을 때 품절은 뺀다(손님이 이름을 말한 메뉴만 품절이어도 놓는다). 한 화면에 다 못 놓으면 틀이 쪽을 나눈다.
  "~ 안 들어간 것", "~ 못 먹어요"는 그 재료가 알레르기에 적힌 메뉴를 뺀다. 손님의 말과 메뉴판의 이름이 다를 수 있다(밀가루→밀, 계란·달걀→알류, 소고기→쇠고기, 콩·두부→대두, 조개·바지락→조개류).
  선택 사항으로 더하는 재료(치즈, 계란프라이)는 고르지 않으면 들어가지 않는다.
  맵기는 메뉴판의 숫자로 가린다. "매운 것"은 2 이상, "안 매운 것"은 0, "조금 매운 것"이나 "덜 매운 것"은 1.
- 두세 메뉴를 견줘 달라는 말: menu_list 화면에 compare 하나. compare는 자리를 많이 차지하므로 say를 적지 않는다.
- 메뉴 하나를 묻는 말("이거 매워요?"): menu_detail 화면에 그 메뉴를 놓고 say로 답한다.
- 담아 달라는 말: add_item. 개수를 말하지 않았으면 1. 화면은 따로 띄우지 않아도 된다(코드가 보던 화면에 합계를 다시 그린다).
- 담은 것을 고치거나 빼 달라는 말: 지금 상태의 줄 번호(line_id)로 set_qty, set_option, remove_item. 다른 메뉴로 바꿔 달라는 말은 remove_item 뒤에 add_item.
  손님이 어느 메뉴인지 말하지 않았는데 그렇게 고칠 수 있는 줄이 둘 이상이면, 한 줄도 고치지 않고 ask_back 하나만 답한다. 여러 줄을 한꺼번에 고치지 않는다.
  답은 그 줄들의 메뉴 이름과 "둘 다"(셋 이상이면 "모두"). 고칠 수 있는 줄이 하나뿐이거나 손님이 메뉴를 말했으면 묻지 않고 그 줄만 고친다.
  어느 줄을 고칠 수 있는지는 담은 것의 선택 사항을 본다. 바꾸려는 선택 사항의 번호(G로 시작)가 적힌 줄만 고칠 수 있다.
- 글자, 한 화면에 놓는 개수, 언어, 그림: set_style. 글자는 %(min_scale)s~%(max_scale)s, 한 화면에 놓는 개수는 1~6.
  "글씨 크게"는 1.3, "아주 크게"는 %(max_scale)s. "큼직하게 몇 개씩만"은 per_page를 줄인다.
  "원래대로", "처음 크기로", "되돌려 주세요"는 한 단계 줄이는 것이 아니라 처음 값으로 돌리는 것이다. 글자는 %(min_scale)s.
- 손님이 영어로 말하면 set_style로 lang을 en으로 바꾸고, 말도 영어로 적는다.
- 말(say, question, text)은 %(say_limit)d자 안쪽의 짧고 공손한 한 문장. 줄을 나누지 않는다.
- 마지막 단계는 보통 show, ask_back, say, refuse, start_pay, call_staff 가운데 하나다. 주문이나 설정만 바꿀 때는 없어도 된다.

# 화면 설계서(show의 spec)
{"screen": 화면, "say": "건네는 말(없어도 됨)", "parts": [부품, ...], "point_at": "가리킬 곳(없어도 됨)"}
style은 적지 않는다(손님의 화면 설정을 따른다). 가격, 이름, 합계를 적는 칸은 없다.
화면과 그 화면에 놓을 수 있는 부품:
%(screens)s
부품:
%(parts)s
point_at에는 메뉴 번호, 또는 total(합계), confirm(확인 버튼), add(담기 버튼)를 적는다.

# 보기
손님: "마실 거 뭐 있어요?"
{"steps": [{"tool": "show", "spec": {"screen": "menu_list", "say": "마실 것이에요. 드시고 싶은 것을 눌러 주세요.", "parts": [{"part": "menu_card", "menu_id": "M000"}, {"part": "menu_card", "menu_id": "M000"}]}}]}
손님: "이거 두 개로 해 주세요" (담은 것: 줄 1)
{"steps": [{"tool": "set_qty", "line_id": 1, "qty": 2}]}
손님: "양 많이 주세요" (담은 것: 줄 1 잔치국수 {"G02": "regular"}, 줄 2 칼국수 {"G02": "regular"})
{"steps": [{"tool": "ask_back", "question": "어느 것을 곱빼기로 드릴까요?", "answers": ["잔치국수", "칼국수", "둘 다"]}]}
손님: "맛있는 걸로 주세요"
{"steps": [{"tool": "ask_back", "question": "어떤 종류로 드릴까요?", "answers": ["찌개·탕", "밥", "면"]}]}
손님: "직원 부르는 버튼은 치워 주세요"
{"steps": [{"tool": "refuse", "text": "직원 호출 버튼은 늘 화면에 있어야 해요."}]}
보기의 M000은 자리만 잡아 둔 것이다. 실제 번호는 아래 메뉴판에서 고른다."""


def _tools() -> str:
    lines = []
    for name, (must, may, about) in TOOLS.items():
        boxes = ", ".join(list(must) + [f"{box}(생략 가능)" for box in may]) or "칸 없음"
        lines.append(f"- {name}: {about}. 칸: {boxes}")
    return "\n".join(lines)


def _screens() -> str:
    usable = ("menu_list", "menu_detail", "cart", "ask")  # 결제 화면과 영수증은 코드가 띄운다
    return "\n".join(f"- {screen}: {', '.join(sorted(SCREENS[screen][0]))}" for screen in usable)


def _parts() -> str:
    usable = ("menu_card", "menu_detail", "compare", "cart", "qty", "option_picker", "ask", "notice")
    lines = []
    for kind in usable:
        about, must, may = PARTS[kind]
        boxes = ", ".join(list(must) + [f"{box}(생략 가능)" for box in may])
        lines.append(f'- {{"part": "{kind}"{", " + boxes if boxes else ""}}}: {about}')
    return "\n".join(lines)


def menu_text(menu: dict) -> str:
    """메뉴판을 AI가 읽기 좋게 줄마다 하나씩 적는다."""
    categories = {c["id"]: c["ko"] for c in menu["categories"]}
    spicy = [label["ko"] for label in menu["spicy_labels"]]
    lines = ["# 메뉴판", "번호 | 이름 | 영어 이름 | 분류 | 값 | 맵기 | 알레르기 | 꼬리표 | 선택 사항 | 설명"]
    for item in menu["items"]:
        lines.append(" | ".join([
            item["id"] + (" 품절" if item["sold_out"] else ""),
            item["ko"], item["en"], categories.get(item["category"], item["category"]), f"{item['price']}원",
            f"{item['spicy']}({spicy[item['spicy']]})", ", ".join(item["allergens"]) or "없음",
            ", ".join(item["tags"]) or "-", ", ".join(item["options"]) or "-", item["desc_ko"],
        ]))
    lines += ["", "# 선택 사항"]
    for group in menu["option_groups"]:
        kind = "하나만 고름" if group["kind"] == "one" else "여럿을 고를 수 있음"
        default = f", 기본 {group['default']}" if group.get("default") else ""
        choices = ", ".join(
            f"{choice['id']}({choice['ko']}"
            + (f", 알레르기 {'·'.join(choice['allergens'])}" if choice.get("allergens") else "")
            + ")"
            for choice in group["choices"]
        )
        lines.append(f"{group['id']} {group['ko']}({kind}{default}): {choices}")
    lines += ["", "알레르기로 표시하는 재료: " + ", ".join(a["ko"] for a in menu["allergens"])]
    lines += ["꼬리표: " + ", ".join(menu["tags"])]
    return "\n".join(lines)


def guide(menu: dict) -> str:
    """지시문. 메뉴판이 바뀌면(품절 등) 지시문도 바뀐다."""
    limits = criteria()["text_scale"]
    rules = RULES % {
        "max_steps": MAX_STEPS, "tools": _tools(), "blanks": ", ".join("{" + blank + "}" for blank in BLANKS),
        "min_scale": limits["min"], "max_scale": limits["max"], "say_limit": SAY_LIMIT,
        "screens": _screens(), "parts": _parts(),
    }
    return rules + "\n\n" + menu_text(menu)


def state_text(state: dict) -> str:
    order, style = state.get("order") or {}, state.get("style") or {}
    lines = ["# 지금 상태", f"보고 있는 화면: {state.get('screen')} ({state.get('page', 0) + 1}/{state.get('pages', 1)}쪽)"]
    lines.append("화면 설정: " + (json.dumps(style, ensure_ascii=False) if style else "기본") + f", 언어 {state.get('lang')}")
    lines.append(f"주문: {order.get('status')}, 손님이 눌러 확인함: {'예' if order.get('confirmed') else '아니요'}")
    if order.get("lines"):
        lines.append("담은 것:")
        for line in order["lines"]:
            options = json.dumps(line["options"], ensure_ascii=False) if line["options"] else "선택 사항 없음"
            lines.append(f"- 줄 {line['line_id']}: {line['menu_id']} {line['name']} {line['qty']}개, {options}")
    else:
        lines.append("담은 것: 없음")
    return "\n".join(lines)


def question(state: dict, text: str, before: list[str] | None = None, trouble: str | None = None) -> str:
    """물음. before는 앞서 오간 말, trouble은 방금 낸 계획에서 잘못된 것."""
    parts = [state_text(state)]
    if before:
        parts.append("# 앞서 오간 말\n" + "\n".join(before))
    parts.append(f'# 손님의 말\n"{text}"')
    if trouble:
        parts.append(trouble)
    return "\n\n".join(parts)


def trouble_text(done: list[str], problems: list[str], left: int, again: int = 1) -> str:
    lines = [f"# 방금 낸 계획의 결과(고쳐 쓰기 {again}번째)"]
    lines += [f"- 됨: {each}" for each in done]
    lines += [f"- 안 됨: {each}" for each in problems]
    lines.append("이미 된 단계는 다시 적지 않는다. 지금 상태를 보고 남은 일만 steps로 다시 적는다.")
    lines.append(f"화면은 앞으로 {left}번 더 낼 수 있다." if left > 0 else "화면은 더 낼 수 없다. say나 refuse로만 답한다.")
    return "\n".join(lines)


def _closed(text: str) -> str:
    """빠뜨린 닫는 괄호를 채워 준다. 글 안의 괄호는 세지 않는다.

    K-EXAONE은 깊이 겹친 답의 가운데나 끝에서 닫는 괄호 하나를 빠뜨릴 때가 있다(연습 채점에서 열 번에 두세 번).
    닫는 괄호가 지금 닫을 차례의 것과 다르면, 그 괄호의 짝이 나올 때까지 사이의 것을 먼저 닫는다.
    짝이 없는 닫는 괄호는 버린다. 이렇게 읽은 계획도 도구와 검사기를 그대로 지나므로, 잘못 읽으면 거기서 걸린다.
    """
    text = text.strip().removesuffix("```").strip()
    out, open_now, in_text, skip = [], [], False, False
    for char in text:
        if skip:
            skip = False
        elif in_text:
            skip, in_text = char == "\\", char != '"'
        elif char == '"':
            in_text = True
        elif char in "{[":
            open_now.append("}" if char == "{" else "]")
        elif char in "}]":
            if char not in open_now:
                continue
            while open_now[-1] != char:
                out.append(open_now.pop())
            open_now.pop()
        out.append(char)
    return "".join(out) + "".join(reversed(open_now))


def plan(answer: str) -> list[dict]:
    """AI의 답에서 계획을 꺼낸다. 모양이 틀리면 PlanError. 도구의 칸 이름까지만 보고, 값은 도구가 본다."""
    start = answer.find("{") if isinstance(answer, str) else -1
    if start < 0:
        raise PlanError(["답에 JSON 객체가 없음"])
    try:
        data, _ = json.JSONDecoder().raw_decode(answer, start)  # 앞뒤에 ``` 나 한두 마디가 붙어 와도 읽는다
    except (ValueError, RecursionError):
        try:  # 끝의 괄호를 빠뜨린 답이 가끔 온다. 닫는 괄호만 모자라면 채워서 읽는다
            data = json.loads(_closed(answer[start:]))
        except (ValueError, RecursionError):
            raise PlanError(["답을 JSON으로 읽을 수 없음. 괄호의 짝을 맞춰 다시 적음"]) from None
    if not isinstance(data, dict):
        raise PlanError(["답에 JSON 객체가 없음"])
    steps = data.get("steps") if isinstance(data, dict) else None
    if not isinstance(steps, list) or not steps:
        raise PlanError(['답은 {"steps": [...]} 모양이어야 하고 단계가 하나는 있어야 함'])
    if len(steps) > MAX_STEPS:
        raise PlanError([f"단계가 {len(steps)}개. {MAX_STEPS}개까지만 됨"])
    problems = []
    for index, step in enumerate(steps, 1):
        tool = step.get("tool") if isinstance(step, dict) else None
        if tool not in TOOLS:
            problems.append(f"{index}번째 단계: 모르는 도구 {tool!r}. 쓸 수 있는 것은 {', '.join(TOOLS)}")
            continue
        must, may, _ = TOOLS[tool]
        boxes = set(step) - {"tool"}
        missing, extra = [box for box in must if box not in boxes], sorted(boxes - set(must) - set(may))
        if missing:
            problems.append(f"{index}번째 단계 {tool}: {', '.join(missing)} 칸이 없음")
        if extra:
            problems.append(f"{index}번째 단계 {tool}: 모르는 칸 {', '.join(extra)}. 금액을 적는 칸은 없음")
    if problems:
        raise PlanError(problems)
    return steps
