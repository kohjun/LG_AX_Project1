"""한 테이블의 주문 한 바퀴. 손님의 터치와 말을 받아 주문을 바꾸고 다음 화면을 띄운다.

    table = Table(menu, number=3)
    table.start()                  로봇이 테이블에 왔다
    table.touch("open:M012")       손님이 화면을 눌렀다
    table.hear("안 매운 거 뭐 있어요?")   손님이 말했다
    table.present()                손님이 카드나 휴대폰을 댔다
    table.nudge()                  한동안 입력이 없어 한 번 묻는다
    table.drop()                   화면 제작이 하던 일을 버린다(손님이 기다리다 그만둠)
    table.leave()                  로봇이 떠났다

터치는 AI를 거치지 않는다. 틀이 누를 곳마다 적어 둔 일(act)을 읽어, 코드가 주문을 바꾸고 기본 화면을 띄운다.
말은 화면 제작(maker)에 넘긴다. 화면 제작은 Tools에 있는 도구만 쓸 수 있고, 도구가 하는 일도 모두 이 파일의 코드다.
주문 내역을 눌러 확인하는 일(confirm)은 도구에 없으므로, 말만으로는 결제로 넘어가지 못한다.

손님에게 보이는 화면은 하나도 빠짐없이 검사기를 거친다. 통과한 것만 보이고(shown), 걸러진 것은 따로 남는다(blocked).
화면 제작이 없거나, 끊기거나, 낸 화면이 검사를 통과하지 못하면 기본 화면으로 물러난다.
"""

from __future__ import annotations

import functools
import threading
import time
from typing import Callable

from core.checker import check_spec
from core.frame import WORDS, Screen, fill
from core.menu import ONE, Menu
from core.order import CANCELLED, ORDERING, PAID, PAYING, TOUCH, Order, OrderError
from core.pay import DECLINED, METHODS, PayError, VirtualPay
from core.screens import basic, edit
from core.spec import STYLE_DEFAULTS, style_problems

MAX_TRIES = 3  # 화면 제작이 말 한 번에 낼 수 있는 화면. 처음 한 번과 고치기 두 번
STEP = 0.1  # 글자 배율을 낮춰 볼 때의 간격

# 그 주문의 상태에서 코드가 띄울 수 있는 화면과, 돌아갈 곳이 없을 때 띄우는 화면
VIEWS = {
    ORDERING: ("menu_list", "menu_detail", "cart", "edit", "ask", "pay_methods"),  # 결제 방법은 눌러 확인한 뒤에만
    PAYING: ("pay_methods", "pay_wait"),
    PAID: ("receipt",),
}
HOME = {ORDERING: "menu_list", PAYING: "pay_methods", PAID: "receipt"}

SAYS = {
    # 이름: (한국어, 영어). {count}, {total} 같은 빈칸은 틀이 주문의 값으로 채운다
    "added": ("<name> 담았어요. 더 고르거나 합계를 눌러 주세요.", "Added <name>. Pick more, or touch the total."),
    "removed": ("뺐어요.", "Removed."),
    "updated": ("주문을 고쳤어요. 지금 {count}개, 합계 {total}.", "Order updated. {count} now, total {total}."),
    "need_confirm": (
        f"맞으면 '{WORDS['confirm'][0]}'를 눌러 주세요.",
        f"If it is right, touch '{WORDS['confirm'][1]}'.",
    ),
    "next_share": ("{paid} 받았어요. 다음 분 차례예요. 남은 돈 {remaining}.", "Received {paid}. Next person, please. {remaining} left."),
    "declined": ("결제가 되지 않았어요. 다시 하거나 다른 방법을 골라 주세요.", "The payment did not go through. Try again or pick another way."),
    "timeout": ("결제 단말이 답하지 않았어요. 다시 해 주세요.", "The payment terminal did not answer. Please try again."),
    "pay_trouble": ("결제 단말에 문제가 있어요. 직원을 불렀어요.", "The payment terminal has a problem. Staff are coming."),
    "pay_stopped": ("결제를 멈췄어요. 방법을 다시 골라 주세요.", "Payment stopped. Please pick a way to pay again."),
    "back_to_order": ("결제를 멈췄어요. 담은 것을 고칠 수 있어요.", "Payment stopped. You can change your order."),
    "paid_no_cancel": ("이미 낸 돈이 있어 취소할 수 없어요. 직원을 불렀어요.", "Part is already paid, so I cannot cancel. Staff are coming."),
    "staff": ("직원을 불렀어요. 잠시만 기다려 주세요.", "Staff are coming. One moment, please."),
    "cancelled": ("주문을 취소했어요.", "The order is cancelled."),
    "cancel_q": ("담은 것을 모두 지우고 주문을 취소할까요?", "Clear everything and cancel the order?"),
    "cancel_yes": ("네, 취소할게요", "Yes, cancel"),
    "cancel_no": ("아니요, 계속할게요", "No, keep going"),
    "not_heard": ("잘 못 알아들었어요. 화면을 눌러 주세요.", "Sorry, I missed that. Please touch the screen."),
    "refused": ("그건 해 드릴 수 없어요.", "Sorry, I cannot do that."),
    "cannot": ("그렇게는 할 수 없어요.", "That cannot be done."),
    "sold_out": ("품절이라 담을 수 없어요.", "That one is sold out."),
    "bad_qty": ("한 가지는 스무 개까지 담을 수 있어요.", "Up to twenty of one item, please."),
    "broken": ("화면을 만들지 못했어요. 직원을 불렀어요.", "I could not make the screen. Staff are coming."),
    "more_q": ("더 필요하신 것이 있나요?", "Do you need anything else?"),
    "more_look": ("더 볼게요", "Still looking"),
    "more_order": ("이대로 주문할게요", "Order these"),
    "more_stop": ("주문 안 할게요", "No order, thanks"),
    "still_there": ("계속하시려면 화면을 눌러 주세요.", "Touch the screen to keep going."),
    "gave_up": ("찾지 못했어요. 화면을 눌러 골라 주세요.", "I could not find it. Please touch the screen."),
}


class TableError(Exception):
    """테이블에 할 수 없는 일을 시켰다. 지금 화면에 없는 곳을 눌렀거나, 틀린 화면 설정을 넘겼다."""


class Dropped(TableError):
    """버려진 일이 도구를 불렀다. 손님이 기다리다 그만둔 뒤에 온 AI의 답은 여기서 멈춘다."""


class Table:
    def __init__(
        self,
        menu: Menu,
        number: int = 1,
        *,
        maker: Callable[["Tools", str], object] | None = None,
        gateway=None,
        lang: str = "ko",
    ):
        self.menu, self.number = menu, number
        self.maker = maker  # 화면 제작. maker(tools, 손님의 말)
        self.gateway = gateway or VirtualPay()
        self.base_lang = lang
        self.order: Order | None = None
        self.style: dict = {}  # 이 손님의 화면 설정. 주문이 끝나면 지운다
        self.spec: dict = {}
        self.page, self.pages = 0, 1
        self.view: tuple[str, dict] | None = None  # 코드가 띄운 화면이면 (이름, 넘긴 것). 화면 제작이 낸 화면이면 None
        self.shown: list[dict] = []  # 손님에게 보인 화면과 검사 결과
        self.blocked: list[dict] = []  # 검사에 걸려 보이지 않은 화면
        self.log: list[dict] = []  # 받은 입력과 한 일
        self.staff_calls: list[dict] = []
        self.done: list[Order] = []  # 끝난 주문
        self.guests = 0  # 이 테이블에서 주문을 연 손님의 수
        self.tools = Tools(self)
        self._lock = threading.RLock()  # 화면 제작이 다른 줄기에서 돌 때, 도구 하나와 터치 하나가 섞이지 않게
        self._by = "basic"
        self._answers: list[Callable[[], None]] | None = None
        self._from: dict | None = None  # 메뉴를 열기 전에 보던 목록
        self._mark = None
        self._turn: dict = self._new_turn("on", "")
        self._go("face")
        self._close_turn(self._turn, time.perf_counter())

    # 읽기

    @property
    def lang(self) -> str:
        return self.style.get("lang", self.base_lang)

    def screen(self) -> Screen:
        """지금 손님이 보고 있는 화면."""
        return fill(self.spec, self.menu, None if self._by == "last" else self.order, page=self.page)

    def state(self) -> dict:
        """화면 제작에 건네는 지금 상태. 여기 나온 값을 고쳐도 테이블은 바뀌지 않는다."""
        return {
            "table": self.number,
            "guest": self.guests,  # 몇 번째 손님인가. 화면 제작이 앞 손님과 오간 말을 지울 때 본다
            "lang": self.lang,
            "style": dict(self.style),
            "screen": self.spec.get("screen"),
            "page": self.page,
            "pages": self.pages,
            "order": self.order.to_dict(self.lang) if self.order is not None else None,
        }

    # 받는 것

    def start(self) -> dict:
        """로봇이 테이블에 왔다. 새 주문을 열고 메뉴판을 띄운다."""
        return self._input("start", "", self._begin)

    def touch(self, act: str) -> dict:
        """손님이 화면의 누를 곳을 눌렀다. 지금 화면에 있는 것만 누를 수 있다."""
        if self.screen().target(act) is None:
            raise TableError(f"지금 화면에 누를 곳 {act!r}이(가) 없음")
        return self._input("touch", act, lambda: self._touch(act))

    def hear(self, text: str) -> dict:
        """손님이 말했다. 화면 제작이 AI를 기다리는 동안에는 잠그지 않는다. 그래야 그 사이에 drop()으로 버릴 수 있다."""
        return self._input("say", text, lambda: self._heard(text), hold=False)

    def nudge(self) -> dict:
        """한동안 입력이 없었다. 주문 중이면 더 필요한지 묻고, 아니면 보던 화면에 한마디 한다."""
        return self._input("nudge", "", self._nudge)

    def drop(self) -> dict:
        """화면 제작이 하던 일을 버린다. 그 뒤에 온 답은 주문에도 화면에도 닿지 못한다. 이미 바뀐 것은 그대로 둔다."""
        with self._lock:
            self.tools.open = False
            self.tools = Tools(self)
            return self._input("drop", "", self._dropped)

    def present(self) -> dict:
        """손님이 카드나 휴대폰을 댔다. 결제를 기다리는 화면에서만 받는다."""
        if self.view is None or self.view[0] != "pay_wait":
            raise TableError("결제를 기다리는 화면이 아님")
        return self._input("pay", self.view[1]["method"], self._pay)

    def leave(self) -> dict:
        """로봇이 떠났다. 이 손님의 것을 지우고 얼굴로 돌아간다."""
        return self._input("leave", "", self._end)

    # 입력 하나를 처음부터 끝까지

    def _new_turn(self, kind: str, what: str) -> dict:
        return {
            "n": len(self.log), "in": kind, "what": what, "did": [], "reply": None, "shows": 0, "tries": 0, "error": None,
            "maker": None,  # 화면 제작이 남긴 쪽지. 어느 갈래로 갔는지, AI를 몇 번 불렀는지
        }

    def _close_turn(self, turn: dict, began: float) -> dict:
        turn["sec"] = time.perf_counter() - began
        turn["screen"] = self.spec.get("screen")
        self.log.append(turn)
        return turn

    def _input(self, kind: str, what: str, work: Callable[[], None], hold: bool = True) -> dict:
        began = time.perf_counter()
        with self._lock:
            turn = self._turn = self._new_turn(kind, what)
        try:
            if hold:
                with self._lock:
                    work()
            else:
                work()
        except OrderError as error:  # 주문이 받지 않는 일. 주문은 그대로 두고 까닭을 알린다
            with self._lock:
                turn["error"] = error.code
                if self._turn is turn:  # 버려진 일이면 화면을 건드리지 않는다
                    self._refresh(say=self._word(error.code if error.code in SAYS else "cannot"))
        return self._close_turn(turn, began)

    # 터치

    def _touch(self, act: str) -> None:
        verb, *args = act.split(":")
        getattr(self, f"_on_{verb}")(*args)

    def _on_open(self, menu_id: str) -> None:
        self._from = {"spec": self.spec, "page": self.page, "view": self.view, "by": self._by}
        self._go("menu_detail", menu_id=menu_id)

    def _on_add(self, menu_id: str) -> None:
        self.order.add_item(menu_id)
        say = self._word("added").replace("<name>", self.menu.get(menu_id).name(self.lang))
        self._back_to_list(say)

    def _on_cart(self) -> None:
        self._go("cart")

    def _on_edit(self, line_id: str) -> None:
        self._go("edit", line_id=int(line_id))

    def _on_qty(self, line_id: str, qty: str) -> None:
        self.order.set_qty(int(line_id), int(qty))
        self._go("edit", line_id=int(line_id))

    def _on_remove(self, line_id: str) -> None:
        self.order.remove_item(int(line_id))
        self._go("cart", say=self._word("removed"))

    def _on_option(self, line_id: str, group_id: str, choice: str) -> None:
        line = self.order.line(int(line_id))
        if self.menu.group(group_id).kind == ONE:
            value: object = choice
        else:  # 여럿을 고르는 것은 누를 때마다 넣었다 뺀다
            picked = list(line.options[group_id])
            value = [c for c in picked if c != choice] if choice in picked else picked + [choice]
        line = self.order.set_option(line.line_id, group_id, value)  # 다른 줄과 같아지면 합쳐져 줄 번호가 바뀐다
        self._go("edit", line_id=line.line_id)

    def _on_answer(self, index: str) -> None:
        if self._answers is not None:
            self._answers[int(index)]()
            return
        # 화면 제작이 물은 것이라 답의 뜻은 화면 제작만 안다. 고른 답의 글을 손님의 말로 넘긴다
        part = next(part for part in self.spec["parts"] if part["part"] == "ask")
        self._heard(part["answers"][int(index)])

    def _on_confirm(self) -> None:
        self.order.confirm(TOUCH)
        self._go("pay_methods")

    def _on_split(self, parts: str) -> None:
        self._split(int(parts))
        self._go("pay_methods")

    def _on_pay(self, method: str) -> None:
        if self.order.status == ORDERING:
            self.order.start_pay(1)
        self._go("pay_wait", method=method)

    def _on_page(self, page: str) -> None:
        self.page = max(0, min(int(page), self.pages - 1))

    def _on_home(self) -> None:
        self._go("menu_list")

    def _on_cancel(self) -> None:
        order = self.order
        if order.status == PAYING:
            if self.view is not None and self.view[0] == "pay_wait":
                self._go("pay_methods", say=self._word("pay_stopped"))
            elif order.paid():  # 로봇은 낸 돈을 돌려줄 수 없다
                self._staff("결제 중 취소. 이미 낸 돈이 있음")
                self._go("pay_methods", say=self._word("paid_no_cancel"))
            else:
                order.back_to_order()
                self._go("cart", say=self._word("back_to_order"))
        elif order.lines:  # 담은 것이 있으면 한 번 더 묻는다
            self._go("ask_cancel", back=self.view)
        else:
            self._cancel()

    def _on_staff(self) -> None:
        self._staff("손님이 화면에서 부름")
        self._refresh(say=self._word("staff"))

    # 결제

    def _split(self, parts: int) -> None:
        if self.order.status == ORDERING:
            self.order.start_pay(parts)
        else:
            self.order.resplit(parts)

    def _pay(self) -> None:
        try:
            result = self.order.pay(self.gateway, self.view[1]["method"])
        except PayError as error:  # 결제 창구가 엉뚱한 답을 했다. 받은 것으로 치지 않는다
            self._turn["error"] = f"PayError: {error}"
            self._staff("결제 단말의 답이 요청과 다름")
            self._go("pay_methods", say=self._word("pay_trouble"))
            return
        if self.order.status == PAID:
            self._go("receipt")
            self.style = {}  # 영수증까지만 그 손님의 설정으로 보여 주고 지운다
        elif result.ok:
            self._go("pay_methods", say=self._word("next_share"))
        else:
            self._go("pay_methods", say=self._word("declined" if result.status == DECLINED else "timeout"))

    # 시작과 끝

    def _begin(self) -> None:
        if self.order is not None:
            self.done.append(self.order)
        self.order = Order(self.menu, self.number)
        self.guests += 1
        self.style, self._from = {}, None
        self._go("menu_list")

    def _cancel(self) -> None:
        self.order.cancel()
        self.style, self._from = {}, None
        self._go("face", notice=self._word("cancelled"))

    def _end(self) -> None:
        if self.order is not None:
            if self.order.status in (ORDERING, PAYING):
                self.order.cancel()  # 이미 낸 돈이 있으면 여기서 막혀 떠나지 못한다
            self.done.append(self.order)
        self.order, self.style, self._from = None, {}, None
        self._go("face")

    def _staff(self, reason: str) -> None:
        self.staff_calls.append({"turn": self._turn["n"], "table": self.number, "reason": reason})
        self._turn["did"].append(("call_staff", reason))

    # 말

    def _heard(self, text: str) -> None:
        with self._lock:
            if self.order is None or self.order.status in (PAID, CANCELLED):
                self._begin()  # 말을 건 사람은 새 손님이다
            turn, tools = self._turn, self.tools
            if self.maker is None:
                self._ask()
                return
            before, shows = self._changes(), turn["shows"]
        try:
            note = self.maker(tools, text)  # 오래 걸릴 수 있다. 잠그지 않고 기다린다
            turn["maker"] = note if isinstance(note, dict) else None
        except Exception as error:  # 화면 제작이 끊기거나 틀려도 주문은 이어진다
            turn["error"] = f"{type(error).__name__}: {error}"
        with self._lock:
            if not tools.open:  # 기다리는 사이에 버려졌다. 화면은 drop()이 이미 정했다
                turn["error"], turn["reply"] = "dropped", "dropped"
                return
            self._after_maker(turn, before, shows)

    def _after_maker(self, turn: dict, before: tuple, shows: int) -> None:
        if turn["shows"] == shows:
            if self._changes() != before:  # 주문이나 화면 설정만 바꾸고 화면은 내지 않았다
                order_changed = self._changes()[0] != before[0]
                self._refresh(say=self._word("updated") if order_changed else None)
                turn["reply"] = "done"
            else:
                self._ask(by="fallback")
        elif self._mark != self._order_state():
            # 화면을 띄운 뒤에 주문을 바꿨다. 낡은 금액이 남지 않게 지금 주문으로 다시 검사한다
            result = self._check(self.spec)
            if result["pass"]:
                self._put(self.spec, result, self._by, self.view, self._answers)
            else:
                self._block(self.spec, result, self._by)
                self._refresh(by="fallback")

    def _nudge(self) -> None:
        if self.order is not None and self.order.status == ORDERING:
            self._go("ask_more", back=self.view)
        else:
            self._refresh(say=self._word("still_there"))
        self._turn["reply"] = "nudge"

    def _dropped(self) -> None:
        if self.order is not None and self.order.status in HOME:
            self._refresh(say=self._word("gave_up"), by="fallback")
        else:
            self._go("face", by="fallback")
        self._turn["reply"] = "dropped"

    def _ask(self, by: str = "basic") -> None:
        """알아듣지 못했을 때. 주문 중이면 되묻는 기본 화면, 아니면 보던 화면에 한마디."""
        if self.order.status == ORDERING:
            self._go("ask", by=by)
            self._turn["reply"] = "ask"
        else:
            self._refresh(say=self._word("not_heard"), by=by)
            self._turn["reply"] = "none"

    def _changes(self) -> tuple:
        return self._order_state(), dict(self.style)

    def _order_state(self):
        return self.order.to_dict() if self.order is not None else None

    # 화면을 띄우는 곳. 모든 화면이 여기를 지난다

    def _word(self, key: str) -> str:
        return SAYS[key][self.lang == "en"]

    def _check(self, spec: dict) -> dict:
        return check_spec(spec, self.menu, self.order)

    def _record(self, spec: dict, result: dict, by: str) -> dict:
        return {
            "turn": self._turn["n"], "by": by, "screen": spec.get("screen") if isinstance(spec, dict) else None,
            "spec": spec, "pass": result["pass"], "fails": result["fails"], "table": result["table"],
            "pages": result["pages"],
        }

    def _block(self, spec: dict, result: dict, by: str) -> None:
        self.blocked.append(self._record(spec, result, by))

    def _put(self, spec: dict, result: dict, by: str, view, answers) -> None:
        """화면을 손님에게 보인다. 검사 결과와 함께 적어 둔다."""
        self.spec, self.page, self.pages = spec, 0, max(result["pages"], 1)
        self.view, self._by, self._answers = view, by, answers
        self._mark = self._order_state()
        self.shown.append(self._record(spec, result, by))
        self._turn["shows"] += 1

    def _scales(self, own: float) -> list[float]:
        """손님이 바란 글자 크기부터 한 단계씩 낮춰 본다. 그 화면에 다 들어가는 가장 큰 크기를 쓰게 된다."""
        base = STYLE_DEFAULTS["text_scale"]
        scales = [self.style.get("text_scale", own)]
        while scales[-1] - STEP > base + 1e-9:
            scales.append(round(scales[-1] - STEP, 1))
        return scales if scales[-1] <= base else scales + [base]

    def _styled(self, spec: dict, scale: float) -> dict:
        style = {**spec.get("style", {}), "lang": self.lang, "text_scale": scale}
        style.update({key: self.style[key] for key in ("per_page", "pictures") if key in self.style})
        return {**spec, "style": style}

    def _spec(self, name: str, kw: dict) -> tuple[dict, list | None]:
        """코드가 띄우는 화면의 설계서와, 되묻는 화면이면 답마다 할 일."""
        lang = self.lang
        if name == "edit":
            return edit(self.menu, self.order, kw["line_id"], lang=lang), None
        if name == "ask_cancel":
            answers = [self._word("cancel_yes"), self._word("cancel_no")]
            spec = {"screen": "ask", "style": {"lang": lang},
                    "parts": [{"part": "ask", "question": self._word("cancel_q"), "answers": answers}]}
            return spec, [self._cancel, lambda: self._return_to(kw.get("back"))]
        if name == "ask_more":
            back = lambda: self._return_to(kw.get("back"))  # noqa: E731
            if self.order.lines:
                answers = [self._word("more_look"), self._word("more_order"), self._word("more_stop")]
                does = [back, lambda: self._go("cart", point=("confirm", "next")), self._cancel]
            else:
                answers, does = [self._word("more_look"), self._word("more_stop")], [back, self._cancel]
            spec = {"screen": "ask", "style": {"lang": lang},
                    "parts": [{"part": "ask", "question": self._word("more_q"), "answers": answers}]}
            return spec, does
        if name == "ask":
            does = [lambda: self._go("menu_list"), lambda: self._go("cart"), self._on_staff]
            return basic("ask", self.menu, lang=lang), does
        if name == "face":
            spec = basic("face", self.menu, lang=lang)
            if kw.get("notice"):
                spec["parts"] = spec["parts"] + [{"part": "notice", "text": kw["notice"]}]
            return spec, None
        return basic(name, self.menu, lang=lang, **kw), None

    def _go(self, name: str, *, say: str | None = None, point=(), by: str = "basic", must: bool = True, **kw) -> bool:
        """코드가 만든 화면을 띄운다. 손님의 화면 설정을 입혀 보고, 넘치면 글자를 낮춘다.

        어떻게 해도 검사를 통과하지 못하면 마지막 화면으로 물러난다. must가 거짓이면 아무것도 하지 않고 알리기만 한다.
        """
        spec, answers = self._spec(name, kw)
        shapes = [spec]
        if say is not None:
            if name == "menu_detail":  # 설명을 빼면 건네는 말이 들어갈 자리가 난다
                shapes.append({**spec, "parts": [{k: v for k, v in part.items() if k != "desc"} for part in spec["parts"]]})
            shapes = [{**shape, "say": say} for shape in shapes]
        same = self.view == (name, kw)
        page = self.page
        points = [point] if isinstance(point, str) else list(point)
        tries = []
        for scale in self._scales(spec.get("style", {}).get("text_scale", STYLE_DEFAULTS["text_scale"])):
            for shape in shapes:
                for name_to_point in (*points, None):
                    trial = self._styled(shape, scale)
                    if name_to_point is not None:
                        trial["point_at"] = name_to_point
                    tries.append((trial, self._check(trial)))
                    if tries[-1][1]["pass"]:
                        self._put(trial, tries[-1][1], by, (name, kw), answers)
                        if same:  # 같은 화면을 다시 그린 것이면 보던 쪽에 머문다
                            self.page = min(page, self.pages - 1)
                        return True
        home = HOME.get(self.order.status) if self.order is not None else None
        if say is not None and home not in (None, name):
            return self._go(home, say=say, by=by, must=must)  # 그 화면에 말이 들어가지 않는다. 그 상태의 첫 화면에서 말한다
        self._block(*tries[0], by)
        if must:
            self._last_resort()
        return False

    def _last_resort(self) -> None:
        """기본 화면조차 검사에 걸렸다. 금액이 하나도 없는 얼굴 화면에 알리고 직원을 부른다."""
        self._staff("화면을 만들지 못함")
        spec = basic("face", self.menu, lang=self.lang)
        spec["parts"] = spec["parts"] + [{"part": "notice", "text": self._word("broken")}]
        self._put(spec, check_spec(spec, self.menu, None), "last", None, None)  # 주문을 넘기지 않아 합계도 나오지 않는다

    def _return_to(self, view) -> None:
        name, kw = view if view is not None else (HOME[self.order.status], {})
        self._go(name, **kw)

    def _refresh(self, say: str | None = None, by: str = "basic", must: bool = True) -> bool:
        """보던 화면을 지금 주문과 화면 설정으로 다시 띄운다. 더는 띄울 수 없는 화면이면 그 상태의 첫 화면으로 간다."""
        status = self.order.status if self.order is not None else None
        if status not in HOME:
            return self._go("face", notice=say, by=by, must=must)
        if self.view is None and self.spec.get("screen") != "face":  # 화면 제작이 낸 화면. 건네는 말만 바꿔 본다
            trial = {**self.spec, "style": {**self.spec.get("style", {}), **self.style}}
            if say is not None:
                trial["say"] = say
            result = self._check(trial)
            if result["pass"]:
                page = self.page
                self._put(trial, result, self._by, None, self._answers)
                self.page = min(page, self.pages - 1)
                return True
        name, kw = self.view if self.view is not None else (HOME[status], {})
        if name not in VIEWS[status] or (name == "pay_methods" and status == ORDERING and not self.order.confirmed):
            name, kw = HOME[status], {}
        if name == "edit" and all(line.line_id != kw["line_id"] for line in self.order.lines):
            name, kw = "cart", {}
        return self._go(name, say=say, by=by, must=must, **kw)

    def _back_to_list(self, say: str) -> None:
        """메뉴를 담은 뒤, 메뉴를 열기 전에 보던 목록과 그 쪽으로 돌아간다. 합계를 가리킨다."""
        came = self._from
        if came is not None and came["view"] is None:  # 화면 제작이 낸 목록(안 매운 것만 추린 목록 등)
            base = {**came["spec"], "say": say, "style": {**came["spec"].get("style", {}), **self.style}}
            for trial in ({**base, "point_at": "total"}, base):
                result = self._check(trial)
                if result["pass"]:
                    self._put(trial, result, came["by"], None, None)
                    self.page = min(came["page"], self.pages - 1)
                    return
        self._go("menu_list", say=say, point="total")
        if came is not None and came["view"] == ("menu_list", {}):
            self.page = min(came["page"], self.pages - 1)


class Tools:
    """화면 제작이 쓸 수 있는 도구. 여기에 없는 일은 화면 제작이 시킬 수 없다.

    주문과 돈은 Order가, 화면은 틀과 검사기가 맡는다. 도구는 그것들을 부르기만 한다.
    """

    NAMES = (
        "state", "menu", "find_menu", "add_item", "remove_item", "set_qty", "set_option", "set_style",
        "check", "show", "ask_back", "say", "refuse", "start_pay", "call_staff",
    )

    def __init__(self, table: Table):
        self._table = table
        self.open = True  # Table.drop()이 닫는다. 닫힌 뒤에는 어느 도구도 듣지 않는다

    def _did(self, name: str, *what) -> None:
        self._table._turn["did"].append((name, *what))

    # 읽기

    def state(self) -> dict:
        return self._table.state()

    def menu(self) -> dict:
        """지금 메뉴판 전체. 품절도 들어 있다. 여기 나온 값을 고쳐도 메뉴판은 바뀌지 않는다."""
        return self._table.menu.to_dict()

    def find_menu(self, **conditions) -> list[dict]:
        """메뉴판에서 찾는다. 조건은 Menu.find와 같다. 모르는 조건은 틀렸다고 알린다."""
        table = self._table
        found = {item.id for item in table.menu.find(**conditions)}
        self._did("find_menu", conditions)
        return [item for item in table.menu.to_dict()["items"] if item["id"] in found]

    # 주문

    def add_item(self, menu_id: str, qty: int = 1, options: dict | None = None) -> dict:
        line = self._table.order.add_item(menu_id, qty, options)
        self._did("add_item", menu_id, qty, options)
        return {"line_id": line.line_id, "qty": line.qty}

    def remove_item(self, line_id: int, qty: int | None = None) -> None:
        self._table.order.remove_item(line_id, qty)
        self._did("remove_item", line_id, qty)

    def set_qty(self, line_id: int, qty: int) -> None:
        self._table.order.set_qty(line_id, qty)
        self._did("set_qty", line_id, qty)

    def set_option(self, line_id: int, group_id: str, choice: object) -> dict:
        line = self._table.order.set_option(line_id, group_id, choice)
        self._did("set_option", line_id, group_id, choice)
        return {"line_id": line.line_id, "qty": line.qty}

    # 화면

    def set_style(self, *, reset: bool = False, **style) -> dict:
        """이 손님의 화면 설정을 바꾼다. text_scale, per_page, lang, pictures. reset이면 먼저 모두 지운다."""
        table = self._table
        found = style_problems(style)
        if found:
            raise TableError("; ".join(found))
        table.style = {**({} if reset else table.style), **style}
        self._did("set_style", style, reset)
        return dict(table.style)

    def check(self, spec: dict) -> dict:
        """띄우지 않고 검사만 한다. 통과하는 모양을 고를 때 쓴다. 낸 횟수로 세지 않고, 손님에게 보이는 것도 없다."""
        table = self._table
        if isinstance(spec, dict) and isinstance(spec.get("style", {}), dict):
            spec = {**spec, "style": {**table.style, **spec.get("style", {})}}
        result = table._check(spec)
        return {"pass": result["pass"], "fails": result["fails"]}

    def show(self, spec: dict) -> dict:
        """화면을 띄운다. 검사를 통과해야 뜬다. 떨어지면 까닭을 돌려주고, 말 한 번에 MAX_TRIES번까지 낼 수 있다."""
        table, turn = self._table, self._table._turn
        if turn["tries"] >= MAX_TRIES:
            return {"pass": False, "fails": [], "left": 0}
        turn["tries"] += 1
        if isinstance(spec, dict) and isinstance(spec.get("style", {}), dict):
            spec = {**spec, "style": {**table.style, **spec.get("style", {})}}  # 따로 적지 않은 것은 손님의 설정을 따른다
        result = table._check(spec)
        self._did("show", spec.get("screen") if isinstance(spec, dict) else None, result["pass"])
        if not result["pass"]:
            table._block(spec, result, "maker")
            return {"pass": False, "fails": result["fails"], "left": MAX_TRIES - turn["tries"]}
        table._put(spec, result, "maker", None, None)
        turn["reply"] = "ask" if spec["screen"] == "ask" else "show"
        return {"pass": True, "fails": [], "left": MAX_TRIES - turn["tries"]}

    def ask_back(self, question: str, answers: list[str]) -> dict:
        """되묻는다. 손님이 답을 누르면 그 답의 글이 손님의 말로 다시 온다."""
        return self.show({"screen": "ask", "parts": [{"part": "ask", "question": question, "answers": list(answers)}]})

    def say(self, text: str) -> dict:
        """주문도 화면도 그대로 두고, 보던 화면에 한마디만 건넨다. 그 말이 검사에 걸리면 건네지 않고 알린다."""
        table = self._table
        ok = bool(text) and table._refresh(say=text, by="maker", must=False)
        self._did("say", text, ok)
        if ok:
            table._turn["reply"] = "say"
        return {"ok": ok}

    def refuse(self, text: str | None = None) -> None:
        """할 수 없다고 말한다. 주문도 화면도 바꾸지 않고, 보던 화면에 그 말만 건넨다."""
        table = self._table
        if not (text and table._refresh(say=text, by="maker", must=False)):
            # 건넨 말이 없거나 규칙에 걸렸다(금액을 직접 적음 등). 정해 둔 말로 한다
            table._refresh(say=table._word("refused"), by="fallback" if text else "maker")
        table._turn["reply"] = "refuse"
        self._did("refuse", text)

    def start_pay(self, method: str | None = None, parts: int | None = None) -> dict:
        """결제 화면으로 넘어간다. 손님이 주문 내역을 눌러 확인한 뒤에만 된다. 아니면 확인 버튼을 가리킨다."""
        table, order = self._table, self._table.order
        if method is not None and method not in METHODS:
            raise TableError(f"모르는 결제 방법 {method!r}")
        self._did("start_pay", method, parts)
        if order.status == ORDERING and not order.confirmed:
            table._go("cart", say=table._word("need_confirm"), point=("confirm", "next"))
            table._turn["reply"] = "guide"
            return {"ok": False, "need": "touch"}
        if parts is not None:
            table._split(parts)
        if method is None:
            table._go("pay_methods")
        else:
            if order.status == ORDERING:
                order.start_pay(1)
            table._go("pay_wait", method=method)
        table._turn["reply"] = "show"
        return {"ok": True}

    def call_staff(self, reason: str = "") -> None:
        table = self._table
        table._staff(reason or "손님이 말로 부름")
        table._refresh(say=table._word("staff"))
        table._turn["reply"] = "staff"


def _guarded(tool: Callable) -> Callable:
    """도구 하나를 통째로 잠그고, 버려진 일이 부른 것이면 받지 않는다."""

    @functools.wraps(tool)
    def run(self, *args, **kwargs):
        with self._table._lock:
            if not self.open:
                raise Dropped("손님이 기다리지 않아 그만둔 일")
            return tool(self, *args, **kwargs)

    return run


for _name in Tools.NAMES:
    setattr(Tools, _name, _guarded(getattr(Tools, _name)))
