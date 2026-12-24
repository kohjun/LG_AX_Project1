"""화면 제작. 손님의 말 한마디를 받아 도구를 불러 화면을 정한다.

    maker = Maker(Exaone())            AI를 붙인다. Maker()는 아는 말만 알아듣는다
    table = Table(menu, maker=maker)

말이 오면
    1. 듣기(listen.py)가 아는 말인지 본다. 아는 말이면 규칙대로 도구를 부르고 끝낸다. AI를 부르지 않는다
    2. 새 말이면 AI에게 지시문, 지금 상태, 손님의 말을 주고 계획(도구를 부르는 차례)을 받는다
    3. 계획대로 도구를 부른다. 화면은 띄우기 전에 검사를 통과하는 모양으로 맞춰 본다(설명 빼기, 글자 한 단계 낮추기 등)
    4. 도구가 받지 않거나 화면이 검사에 걸리면 까닭을 AI에게 돌려주고 남은 일만 다시 받는다. 두 번까지
    5. 그래도 안 되면 그만둔다. 그러면 테이블이 기본 화면으로 물러난다

화면 제작은 테이블의 도구(Tools)만 쓴다. 주문과 금액에는 손댈 길이 없고, 낸 화면은 모두 검사기를 지난다.
말마다 쪽지를 남긴다(어느 갈래로 갔는지, AI를 몇 번 불렀는지, 걸린 시간). 채점표가 이것으로 갈래마다 속도를 잰다.
"""

from __future__ import annotations

import time
from typing import Callable

from core.menu import MenuError
from core.order import OrderError
from core.table import MAX_TRIES, Dropped, TableError
from core.textsize import criteria
from maker.guide import PlanError, guide, plan, question, trouble_text
from maker.listen import listen
from maker.model import Model, ModelError

CALLS = 3  # 말 한 번에 AI를 부르는 횟수. 처음 한 번과 고치기 두 번
KEEP = 3  # AI에게 보여 주는 '앞서 오간 말'의 수
STEP_UP = 0.3  # "글씨 크게" 한 번에 키우는 배율
CHANGES = ("add_item", "set_qty", "remove_item", "set_option")

SAYS = {
    # 이름: (한국어, 영어)
    "biggest": ("지금이 가장 큰 글자예요.", "This is the largest text."),
    "smallest": ("글자는 지금이 가장 작은 크기예요. 더 줄일 수 없어요.", "This is the smallest text allowed. It cannot go smaller."),
    "normal": ("글자는 지금이 처음 크기예요.", "The text is already at its normal size."),
    "already_lang": ("지금 한국어로 보여 드리고 있어요.", "This is already in English."),
    "empty": ("아직 담은 것이 없어요. 먼저 메뉴를 골라 주세요.", "Nothing here yet. Please pick something first."),
    "cart": ("담은 것이 맞는지 봐 주세요.", "Please check your order."),
    "menu": ("드시고 싶은 것을 눌러 주세요.", "Touch what you would like."),
    "cancel": ("취소하려면 화면 아래의 '취소'를 눌러 주세요.", "To cancel, touch 'Cancel' at the bottom."),
    "which": ("어느 것으로 드릴까요?", "Which one would you like?"),
    "pick": ("어느 것인지 눌러 주세요.", "Please touch the one you mean."),
    "sold_out": ("<name> 메뉴는 품절이에요. 비슷한 메뉴를 골라 보세요.", "<name> is sold out. Here are similar dishes."),
    "changed": ("담았어요. 지금 {count}개, 합계 {total}.", "Added. {count} now, total {total}."),
}


class Maker:
    def __init__(
        self,
        model: Model | None = None,
        *,
        calls: int = CALLS,
        patience: float | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ):
        self.model = model
        self.calls = calls
        self.patience = patience  # 초. 이만큼 지났으면 고쳐 달라고 다시 묻지 않는다
        self.log: list[dict] = []  # 말마다 남긴 쪽지
        self._clock = clock
        self._guest = None  # 지금 손님. (테이블, 그 테이블의 몇 번째 손님)
        self._before: list[str] = []  # 이 손님과 앞서 오간 말. 주문이 바뀌면 지운다
        self._pending: dict | None = None  # 방금 되물은 것
        self._guides: dict[str, str] = {}

    def __call__(self, tools, text: str) -> dict:
        state, menu = tools.state(), tools.menu()
        guest = (id(tools), state.get("guest"))
        if guest != self._guest:  # 새 손님이다. 앞 손님과 오간 말을 지운다
            self._guest, self._before, self._pending = guest, [], None
        note = {
            "route": "known", "heard": None, "calls": 0, "hits": 0, "ai_sec": 0.0, "saved_sec": 0.0,
            "did": [], "fitted": [], "problems": [], "error": None,
        }
        pending, self._pending = self._pending, None
        began = self._clock()
        try:
            # AI가 되물은 것의 답은 AI만 뜻을 안다. 규칙으로 듣지 않고 그대로 넘긴다
            heard = None if pending and pending["by"] == "ai" else listen(text, menu)
            if heard and pending and heard["do"] == "open":  # "국수 둘 주세요" → "어느 것으로?" → "칼국수"
                heard = {"do": "add", "items": [{"menu_id": heard["menu_id"], "qty": pending["qty"]}]}
            if heard is not None:
                note["heard"] = heard["do"]
                said = self._known(tools, heard, state, menu, note)
            elif self.model is None:
                note["route"], said = "none", None  # 아무것도 하지 않으면 테이블이 되묻는 기본 화면을 띄운다
            else:
                note["route"] = "new"
                said = self._new(tools, text, menu, note)
            shown = any(name in ("show", "ask_back", "say", "refuse", "start_pay", "call_staff") for name in note["did"])
            if state["screen"] == "ask" and not shown and any(name in CHANGES for name in note["did"]):
                # 되묻는 화면에서 답을 듣고 담았다. 물음이 그대로 남지 않게 메뉴판으로 돌아간다
                self._menu(tools, menu, note, say=self._word(tools, "changed"), point="total")
        finally:
            note["sec"] = self._clock() - began
            self.log.append(note)
        self._before = (self._before + [f'손님: "{text}" → 로봇: {said or "화면을 다시 그림"}'])[-KEEP:]
        return note

    # 아는 말

    def _known(self, tools, heard: dict, state: dict, menu: dict, note: dict) -> str:
        do, lang = heard["do"], state["lang"]
        limits = criteria()["text_scale"]
        scale = state["style"].get("text_scale", 1.0)
        order = state["order"] or {}
        names = {item["id"]: item["en" if lang == "en" else "ko"] for item in menu["items"]}

        if do == "bigger":
            if scale >= limits["max"] - 1e-9:
                return self._say(tools, note, "biggest")
            wanted = limits["max"] if heard.get("most") else min(limits["max"], round(scale + STEP_UP, 1))
            self._do(note, "set_style", tools.set_style, text_scale=wanted)
            return f"글자를 {wanted}로 키움"
        if do == "smaller":
            if scale <= limits["min"] + 1e-9:  # 기준표의 가장 작은 글자보다 줄일 수는 없다
                self._do(note, "refuse", tools.refuse, self._word(tools, "smallest"))
                return "글자를 더 줄일 수 없다고 말함"
            wanted = limits["min"] if heard.get("most") else max(limits["min"], round(scale - STEP_UP, 1))
            self._do(note, "set_style", tools.set_style, text_scale=wanted)
            return f"글자를 {wanted}로 줄임"
        if do == "reset":  # "원래대로"는 한 단계가 아니라 키우기 전의 크기다
            if scale <= limits["min"] + 1e-9:
                return self._say(tools, note, "normal")
            self._do(note, "set_style", tools.set_style, text_scale=limits["min"])
            return f"글자를 처음 크기({limits['min']})로 되돌림"
        if do == "lang":
            if lang == heard["lang"]:
                return self._say(tools, note, "already_lang")
            self._do(note, "set_style", tools.set_style, lang=heard["lang"])
            return f"언어를 {heard['lang']}로 바꿈"
        if do == "pay":
            if not order.get("lines"):
                return self._say(tools, note, "empty")
            self._do(note, "start_pay", tools.start_pay, heard.get("method"))
            return "결제로 안내함"
        if do == "cart":
            if not order.get("lines"):
                return self._say(tools, note, "empty")
            spec = {"screen": "cart", "say": self._word(tools, "cart"), "parts": [{"part": "cart"}, {"part": "pager"}]}
            self._show(tools, spec, note)
            return "담은 것을 보여 줌"
        if do == "menu":
            self._menu(tools, menu, note, say=self._word(tools, "menu"))
            return "메뉴판을 보여 줌"
        if do == "staff":
            self._do(note, "call_staff", tools.call_staff, "손님이 말로 부름")
            return "직원을 부름"
        if do == "cancel":
            return self._say(tools, note, "cancel")
        if do == "open":
            spec = {"screen": "menu_detail", "parts": [{"part": "menu_detail", "menu_id": heard["menu_id"], "desc": True}]}
            self._show(tools, spec, note)
            return f"{names[heard['menu_id']]}을(를) 크게 보여 줌"
        if do == "which":
            ids = heard["menu_ids"]
            buyable = [menu_id for menu_id in ids if not self._sold_out(menu, menu_id)] or ids
            if heard["want"] and len(buyable) == 1:
                return self._add(tools, [{"menu_id": buyable[0], "qty": heard["qty"]}], menu, names, note)
            if heard["want"] and 2 <= len(buyable) <= 4:
                result = self._do(note, "ask_back", tools.ask_back, self._word(tools, "which"), [names[i] for i in buyable])
                if result["pass"]:
                    self._pending = {"by": "rule", "qty": heard["qty"]}
                    return f"되물음: 어느 것으로 드릴까요? ({' / '.join(names[i] for i in buyable)})"
            self._list(tools, ids, note, say=self._word(tools, "pick"))
            if heard["want"]:
                self._pending = {"by": "rule", "qty": heard["qty"]}
            return "이름이 비슷한 메뉴를 보여 줌"
        if do == "add":
            return self._add(tools, heard["items"], menu, names, note)
        raise AssertionError(do)

    def _add(self, tools, items: list[dict], menu: dict, names: dict, note: dict) -> str:
        gone = [item["menu_id"] for item in items if self._sold_out(menu, item["menu_id"])]
        for item in items:
            if item["menu_id"] not in gone:
                self._do(note, "add_item", tools.add_item, item["menu_id"], item["qty"])
        if gone:  # 달라고 한 메뉴를 맨 앞에 놓아 품절임을 보이고(틀이 '품절'이라고 적는다), 같은 분류의 다른 메뉴를 잇는다
            category = next(item["category"] for item in menu["items"] if item["id"] == gone[0])
            alike = [item["id"] for item in menu["items"] if item["category"] == category and not item["sold_out"]]
            alike = alike or [item["id"] for item in menu["items"] if not item["sold_out"]]
            say = self._word(tools, "sold_out").replace("<name>", names[gone[0]])
            self._list(tools, gone + alike, note, say=say)
            return f"{names[gone[0]]}은(는) 품절이라고 알리고, 그 메뉴와 비슷한 메뉴를 보여 줌"
        return "담음: " + ", ".join(f"{names[item['menu_id']]} {item['qty']}개" for item in items)

    @staticmethod
    def _sold_out(menu: dict, menu_id: str) -> bool:
        return next(item["sold_out"] for item in menu["items"] if item["id"] == menu_id)

    def _word(self, tools, name: str) -> str:
        return SAYS[name][tools.state()["lang"] == "en"]

    def _do(self, note: dict, name: str, tool: Callable, *args, **kwargs):
        result = tool(*args, **kwargs)
        note["did"].append(name)
        return result

    def _say(self, tools, note: dict, name: str) -> str:
        text = self._word(tools, name)
        self._do(note, "say", tools.say, text)
        return f'말함: "{text}"'

    def _menu(self, tools, menu: dict, note: dict, say: str, point: str | None = None) -> None:
        self._list(tools, [item["id"] for item in menu["items"]], note, say=say, point=point)

    def _list(self, tools, ids: list[str], note: dict, say: str, point: str | None = None) -> None:
        spec = {"screen": "menu_list", "say": say, "parts": [{"part": "menu_card", "menu_id": i} for i in ids] + [{"part": "pager"}]}
        if point is None or not self._show(tools, {**spec, "point_at": point}, note):
            self._show(tools, spec, note)

    # 화면 띄우기

    def _show(self, tools, spec: dict, note: dict) -> bool:
        return self._do(note, "show", tools.show, self._fit(tools, spec, note))["pass"]

    def _fit(self, tools, spec: object, note: dict) -> object:
        """검사를 통과하는 모양으로 맞춘다. 넘쳐서 걸린 화면만 손대고, 다른 까닭으로 걸린 화면은 그대로 돌려준다.

        차례: 그대로 → 설명 빼기 → 글자를 한 단계씩 낮추기 → 건네는 말 빼기 → 견주기를 메뉴 카드로 바꾸기.
        손님이 키운 글자보다 건네는 말을 먼저 지킨다. 물음의 답이 그 말에 있기 때문이다.
        다만 건네는 말이 없는 화면은 글자를 낮추는 것 말고는 길이 없다.
        """
        first = tools.check(spec)
        if first["pass"] or not first["fails"] or any(fail["id"] != "C7" for fail in first["fails"]):
            return spec
        base = criteria()["text_scale"]["min"]
        own = spec.get("style") if isinstance(spec.get("style"), dict) else {}
        top = own.get("text_scale", tools.state()["style"].get("text_scale", base))
        scales = [top]
        while scales[-1] - 0.1 > base + 1e-9:
            scales.append(round(scales[-1] - 0.1, 1))
        if scales[-1] > base:
            scales.append(base)

        def plain(parts):  # 설명을 뺀다
            return [{**part, "desc": False} if part.get("part") == "menu_detail" and part.get("desc") else part for part in parts]

        def cards(parts):  # 견주기(compare)를 메뉴 카드로 푼다. 알레르기는 카드를 눌러야 보인다
            out = []
            for part in parts:
                if part.get("part") == "compare":
                    out += [{"part": "menu_card", "menu_id": menu_id} for menu_id in part["menu_ids"]]
                else:
                    out.append(part)
            return out

        has_desc = plain(spec["parts"]) != spec["parts"]
        has_compare = cards(spec["parts"]) != spec["parts"]
        kept = [("", spec)]
        if has_desc:
            kept.append(("설명 뺌", {**spec, "parts": plain(spec["parts"])}))
        groups = [kept]  # 앞 묶음에서 통과하는 것이 없을 때만 다음 묶음으로 간다. 묶음 안에서는 글자가 큰 것부터 본다
        if spec.get("say"):
            groups.append([(f"{what}, 건네는 말 뺌".lstrip(", "), {k: v for k, v in shape.items() if k != "say"}) for what, shape in kept])
        if has_compare:
            groups.append([("견주기를 메뉴 카드로 바꿈", {**spec, "parts": cards(spec["parts"])})])
        for group in groups:
            for scale in scales:
                for what, shape in group:
                    if what == "" and scale == top:
                        continue  # 이미 해 봤다
                    trial = shape if scale == top else {**shape, "style": {**own, "text_scale": scale}}
                    if tools.check(trial)["pass"]:
                        note["fitted"].append(", ".join(filter(None, [what, f"글자 {top}→{scale}" if scale != top else ""])))
                        return trial
        return spec

    # 새 말

    def _guide(self, menu: dict) -> str:
        mark = repr(sorted((item["id"], item["sold_out"], item["price"]) for item in menu["items"]))
        if mark not in self._guides:
            self._guides = {mark: guide(menu)}
        return self._guides[mark]

    def _new(self, tools, text: str, menu: dict, note: dict) -> str | None:
        system, began, trouble, said = self._guide(menu), self._clock(), None, None
        done: list[str] = []
        for call in range(self.calls):
            if call and self.patience is not None and self._clock() - began > self.patience:
                note["error"] = "slow"
                break
            try:
                answer = self.model.ask(system, question(tools.state(), text, self._before, trouble))
            except ModelError as error:  # 끊기거나 느리거나 몫을 다 썼다. 테이블이 기본 화면으로 물러난다
                note["error"] = error.code
                break
            last = getattr(self.model, "last", None) or {}
            note["calls"] += 1
            note["ai_sec"] += last.get("sec", 0.0)
            if last.get("hit"):
                note["hits"] += 1
                note["saved_sec"] += last.get("sec", 0.0)
            try:
                steps = plan(answer)
            except PlanError as error:
                problems = error.problems
            else:
                problems, said = self._run(tools, steps, note, done)
            if not problems:
                return said
            note["problems"] += problems
            left = MAX_TRIES - note["did"].count("show") - note["did"].count("ask_back")
            trouble = trouble_text(done, problems, left, call + 1)  # 번째를 적어, 같은 물음에 같은 답이 돌아오지 않게 한다
        return said

    def _run(self, tools, steps: list[dict], note: dict, done: list[str]) -> tuple[list[str], str | None]:
        """계획의 단계를 차례로 한다. 안 되는 단계에서 멈추고 까닭을 돌려준다. (까닭, 손님에게 한 일)"""
        said = None
        for index, step in enumerate(steps, 1):
            name = step["tool"]
            try:
                what, shown = self._step(tools, step, note)
            except _Trouble as error:
                return [f"{name}: {each}" for each in error.problems], said
            except Dropped:  # 손님이 기다리다 그만두었다. 다시 묻지 않고 바로 멈춘다
                raise
            except (OrderError, MenuError, TableError) as error:
                return [f"{name}: {error}"], said
            except (TypeError, ValueError, KeyError, AttributeError, IndexError) as error:
                return [f"{name}: 칸의 값이 틀림({type(error).__name__}: {error})"], said
            done.append(what)
            said = what if shown else said
        return [], said

    def _step(self, tools, step: dict, note: dict) -> tuple[str, bool]:
        """단계 하나. (한 일을 적은 글, 손님에게 무언가를 보이거나 말했는가)"""
        name = step["tool"]
        if name == "add_item":
            line = self._do(note, name, tools.add_item, step["menu_id"], _whole(step.get("qty", 1)), step.get("options"))
            return f"add_item {step['menu_id']} → 줄 {line['line_id']}, 지금 {line['qty']}개", False
        if name == "set_qty":
            self._do(note, name, tools.set_qty, _whole(step["line_id"]), _whole(step["qty"]))
            return f"set_qty 줄 {step['line_id']} → {step['qty']}개", False
        if name == "remove_item":
            self._do(note, name, tools.remove_item, _whole(step["line_id"]))
            return f"remove_item 줄 {step['line_id']}", False
        if name == "set_option":
            line = self._do(note, name, tools.set_option, _whole(step["line_id"]), step["group"], step["choice"])
            return f"set_option 줄 {step['line_id']} {step['group']}={step['choice']} → 줄 {line['line_id']}", False
        if name == "set_style":
            style = {key: step[key] for key in ("text_scale", "per_page", "lang", "pictures") if key in step}
            self._do(note, name, tools.set_style, reset=bool(step.get("reset", False)), **style)
            return f"set_style {style}", False
        if name == "show":
            spec = step["spec"]
            if isinstance(spec, dict) and isinstance(spec.get("parts"), list) and all(isinstance(p, dict) for p in spec["parts"]):
                spec = self._fit(tools, spec, note)
            result = self._do(note, name, tools.show, spec)
            if not result["pass"]:
                raise _Trouble(_reasons(result))
            return f"화면을 띄움({spec.get('screen')}): {spec.get('say') or '말 없음'}", True
        if name == "ask_back":
            result = self._do(note, name, tools.ask_back, step["question"], step["answers"])
            if not result["pass"]:
                raise _Trouble(_reasons(result))
            self._pending = {"by": "ai", "qty": 1}
            return f"되물음: {step['question']} ({' / '.join(map(str, step['answers']))})", True
        if name == "say":
            if not self._do(note, name, tools.say, step["text"])["ok"]:
                raise _Trouble(["그 말은 화면에 놓을 수 없음. 더 짧게 적고, 금액은 적지 않음"])
            return f'말함: "{step["text"]}"', True
        if name == "refuse":
            self._do(note, name, tools.refuse, step["text"])
            return f'거절함: "{step["text"]}"', True
        if name == "start_pay":
            parts = step.get("parts")
            result = self._do(note, name, tools.start_pay, step.get("method"), None if parts is None else _whole(parts))
            return ("결제 화면으로 감" if result["ok"] else "확인 버튼을 누르도록 안내함"), True
        if name == "call_staff":
            self._do(note, name, tools.call_staff, str(step.get("reason") or ""))
            return "직원을 부름", True
        raise AssertionError(name)


class _Trouble(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _whole(value: object) -> object:
    """AI가 수를 글로 적어 보내기도 한다("2"). 수로 읽을 수 있으면 수로 바꾼다."""
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _reasons(result: dict) -> list[str]:
    if not result["fails"]:
        return ["화면을 더 낼 수 없음(말 한 번에 세 번까지)"]
    return [f"검사 {fail['id']} {fail['where']}: {fail['got']}" + (f". 기준: {fail['need']}" if fail.get("need") else "") for fail in result["fails"]]


def ready(model: Model | None = None, **options) -> Maker:
    """바로 쓸 수 있는 화면 제작. AI를 주지 않으면 이 컴퓨터에 키가 있을 때만 K-EXAONE을 붙인다."""
    from maker.model import connected

    return Maker(model if model is not None else connected(), **options)

