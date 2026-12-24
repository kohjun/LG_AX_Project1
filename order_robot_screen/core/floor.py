"""홀. 가상 로봇, 테이블, 화면 제작, 알림을 하나로 잇는다. 로봇 얼굴 화면은 이것 하나만 보면 된다.

    floor = Floor(menu, tables=(1, 2, 3), maker=Maker(model), notifier=Notifier())
    floor.call(2)             2번 테이블이 로봇을 불렀다
    floor.tick()              시간이 흐른 만큼 나아간다. 화면을 그리기 전에 부른다
    floor.screen()            지금 로봇 얼굴에 보일 화면
    floor.touch("open:M012")  손님이 화면을 눌렀다
    floor.say("국물 있는 거 뭐 있어요?")   손님이 말했다
    floor.present()           손님이 카드나 휴대폰을 댔다

로봇의 상태는 대기 → 이동(얼굴) → 도착 → 주문 ⇄ 되묻기 → 결제 → 영수증 → 떠남으로 흐른다.
- 이동하는 동안에는 얼굴을 보여 주고, 테이블에 닿으면 주문 화면으로 바뀐다.
- 한동안(idle) 입력이 없으면 더 필요한지 묻고, 다시 그만큼 지나면 다음 테이블로 간다.
- 결제가 끝났거나 주문이 취소되면 잠깐(linger) 보여 준 뒤 떠난다.
- 새 말은 AI가 답할 때까지 "찾고 있어요"를 보여 준다. 손님은 그만 찾게 할 수 있고, 너무 오래(patience) 걸리면 코드가 그만둔다.
  그만둔 뒤에 온 AI의 답은 주문에도 화면에도 닿지 못한다(Table.drop).

시간은 모두 가정이다. 이 파일은 AI를 모른다. 화면 제작은 Table에 끼워진 것을 그대로 쓴다.
"""

from __future__ import annotations

import threading
import time
from typing import Callable

from core.checker import check_spec
from core.frame import Screen, fill
from core.menu import Menu
from core.money import won
from core.notify import Notifier
from core.order import CANCELLED, PAID, Order
from core.pay import APPROVED, METHODS
from core.robot import MOVING, Robot
from core.screens import basic
from core.table import Table

IDLE_LIMIT = 30.0  # 입력이 없을 때 묻기까지, 묻고 나서 떠나기까지(초)
LINGER = 8.0  # 영수증이나 취소 안내를 보여 주는 시간(초)
PATIENCE = 60.0  # 새 말에 AI의 답을 기다려 주는 시간(초)
QUICK = 0.3  # 이 시간 안에 답이 나오면 "찾고 있어요"를 보이지 않는다(초)
STOP, TO_MENU = "answer:0", "answer:1"  # "찾고 있어요" 화면의 '그만 찾기'와 '메뉴판 보기'

WORDS = {
    # 이름: (한국어, 영어)
    "coming": ("{table}번 테이블로 가고 있어요.", "On my way to table {table}."),
    "resting": ("불러 주시면 갈게요.", "Call me and I will come."),
    "looking": ("찾고 있어요. 잠시만 기다려 주세요.", "Looking for it. One moment, please."),
    "stop": ("그만 찾기", "Stop looking"),
    "to_menu": ("메뉴판 보기", "See the menu"),
}


class Floor:
    def __init__(
        self,
        menu: Menu,
        *,
        tables: tuple[int, ...] = (1, 2, 3),
        maker: Callable | None = None,
        robot: Robot | None = None,
        notifier: Notifier | None = None,
        gateway=None,
        clock: Callable[[], float] = time.monotonic,
        idle: float = IDLE_LIMIT,
        linger: float = LINGER,
        patience: float = PATIENCE,
        quick: float = QUICK,
        on_done: Callable[[Order], None] | None = None,
        on_shown: Callable[[int, dict], None] | None = None,
    ):
        self.menu, self.maker, self.gateway = menu, maker, gateway
        self._clock = clock
        self.robot = robot or Robot(clock=clock)
        self.robot.on_arrived(self._arrived)
        self.notifier = notifier or Notifier(url="")
        self.idle, self.linger, self.patience, self.quick = idle, linger, patience, quick
        self.on_done, self.on_shown = on_done, on_shown  # 끝난 주문과 보인 화면을 적어 두는 곳(데이터베이스)
        self.tables = {number: self._table(number) for number in tables}
        self.at: int | None = None  # 로봇이 앞에 서 있는 테이블
        self.unheard: list[dict] = []  # 알아듣지 못한 말. 손님이 누구인지는 남기지 않는다
        self.events: list[dict] = []  # 홀에서 일어난 일. 가게 주인 화면이 읽는다
        self._last = clock()
        self._nudged = False
        self._job: dict | None = None  # AI를 기다리는 말
        self._seen: dict[int, dict] = {}
        self._next_menu: Menu | None = None

    def _table(self, number: int) -> Table:
        return Table(self.menu, number, maker=self.maker, gateway=self.gateway)

    # 읽기

    @property
    def table(self) -> Table | None:
        return self.tables.get(self.at) if self.at is not None else None

    @property
    def busy(self) -> bool:
        return self._job is not None

    def screen(self) -> Screen:
        """지금 로봇 얼굴에 보일 화면. 어느 것이든 검사기를 통과한 것만 나온다."""
        if self._job is not None:
            return self._job["screen"]
        if self.table is not None:
            return self.table.screen()
        robot = self.robot
        if robot.status == MOVING:
            return self._face("moving", WORDS["coming"][0].format(table=robot.table))
        return self._face("idle", WORDS["resting"][0])

    def state(self) -> dict:
        now = self._clock()
        job = self._job
        return {
            "robot": self.robot.state(),
            "at": self.at,
            "busy": round(now - job["began"], 1) if job else None,
            "asked": job["text"] if job else None,
            "quiet": round(now - self._last, 1) if self.at is not None and not job else None,
            "nudged": self._nudged,
        }

    # 받는 것

    def call(self, table: int) -> int:
        """테이블이 로봇을 불렀다. 몇 번째 차례인지 돌려준다."""
        if table not in self.tables:
            raise KeyError(f"없는 테이블 {table}")
        place = self.robot.call(table)
        self._event("call", table)
        return place

    def touch(self, act: str) -> dict | None:
        """손님이 화면을 눌렀다. 지금 화면에 없는 곳이면 아무 일도 하지 않고 None."""
        table = self.table
        if table is None:
            return None
        if self._job is not None:  # 무엇을 누르든 기다리던 것은 그만둔다. 그다음에 누른 일을 한다
            turn = self.stop()
            if act == STOP:
                return turn
            act = "home" if act == TO_MENU else act
        if table.screen().target(act) is None:
            return None
        return self._after(table.touch(act))

    def say(self, text: str) -> dict | None:
        """손님이 말했다. 답이 바로 나오면 그 결과를, 오래 걸리면 None을 돌려주고 "찾고 있어요"를 보인다."""
        table = self.table
        text = text.strip() if isinstance(text, str) else ""
        if table is None or not text:
            return None
        if self._job is not None:
            self.stop()
        job = {"text": text, "began": self._clock(), "turn": None, "table": table, "screen": self._waiting(table)}
        job["thread"] = threading.Thread(target=self._hear, args=(job,), daemon=True)
        self._job = job
        job["thread"].start()
        job["thread"].join(self.quick)
        return self._finish() if not job["thread"].is_alive() else None

    def present(self) -> dict | None:
        """손님이 카드나 휴대폰을 댔다. 결제를 기다리는 화면이 아니면 None."""
        table = self.table
        if table is None or self._job is not None or table.view is None or table.view[0] != "pay_wait":
            return None
        return self._after(table.present())

    def stop(self, why: str = "손님이 그만 찾게 함") -> dict | None:
        """AI를 기다리던 말을 버린다."""
        job, self._job = self._job, None
        if job is None:
            return None
        turn = job["table"].drop()
        self._unheard(job["text"], why)
        self._event("dropped", job["table"].number, why)
        return self._after(turn)

    def tick(self) -> dict:
        """시간이 흐른 만큼 나아간다. 화면을 그리기 전에 부른다."""
        job = self._job
        if job is not None:
            if not job["thread"].is_alive():
                self._finish()
            elif self._clock() - job["began"] > self.patience:
                self.stop("AI의 답이 너무 늦음")
        happened = self.robot.tick()
        if happened == "left":
            self._event("left", self.robot.table)
        table = self.table
        if table is not None and self._job is None:
            quiet = self._clock() - self._last
            over = table.order is None or table.order.status in (PAID, CANCELLED)
            if over:
                if quiet > self.linger:
                    self._leave()
            elif quiet > self.idle:
                if self._nudged:
                    self._leave()
                else:
                    self._nudged = True
                    self._last = self._clock()
                    self._record(table, table.nudge())
        return self.state()

    def set_menu(self, menu: Menu) -> bool:
        """메뉴판을 바꾼다. 손님을 받는 중이면 그 손님이 끝난 뒤에 바꾼다. 바로 바꿨으면 True.

        주문 중에 값이 바뀌면 손님이 눌러 확인한 합계와 내는 돈이 달라질 수 있다. 그래서 테이블 사이에서만 바꾼다.
        """
        self._next_menu = menu
        return self._swap_menu()

    def _swap_menu(self) -> bool:
        if self._next_menu is None or self.at is not None:
            return False
        self.menu, self._next_menu = self._next_menu, None
        self.tables = {number: self._table(number) for number in self.tables}
        self._seen = {}
        self._event("menu", None)
        return True

    def leave(self) -> bool:
        """지금 테이블을 떠난다(직원이 보냄). 이미 낸 돈이 있으면 떠나지 못하고 False."""
        return self._leave() if self.table is not None else False

    # 안쪽

    def _arrived(self, number: int) -> None:
        self.at = number
        self._seen[number] = {"staff": len(self.tables[number].staff_calls), "pays": 0, "shown": len(self.tables[number].shown)}
        self._event("arrived", number)
        self._after(self.tables[number].start())

    def _leave(self) -> bool:
        table = self.table
        if self._job is not None:
            self.stop("로봇이 떠남")
        order = table.order
        turn = table.leave()
        self._record(table, turn)
        if turn["error"]:  # 이미 낸 돈이 있어 주문을 닫지 못했다. 직원이 와야 한다
            self.notifier.send("stuck", table.number, "나눠 내던 결제가 끝나지 않음. 이미 낸 돈이 있어 로봇이 떠나지 못함")
            self._event("stuck", table.number)
            self._last, self._nudged = self._clock(), True
            return False
        if order is not None and order.status == CANCELLED and order.lines and self.on_done is not None:
            self._safely(self.on_done, order)  # 아무것도 담지 않고 떠난 주문은 적지 않는다
        self._event("done", table.number)
        self.at, self._nudged = None, False
        self.robot.done()
        self._swap_menu()
        return True

    def _hear(self, job: dict) -> None:
        try:
            job["turn"] = job["table"].hear(job["text"])
        except Exception as error:  # 어떤 일이 있어도 홀은 멈추지 않는다
            job["error"] = f"{type(error).__name__}: {error}"

    def _finish(self) -> dict | None:
        job, self._job = self._job, None
        turn = job["turn"]
        if turn is None:
            self._unheard(job["text"], job.get("error", "화면 제작이 멈춤"))
            return self._after(job["table"].drop())
        note = turn.get("maker") or {}
        if turn["error"] or note.get("error") or note.get("route") == "none" or turn["reply"] in ("ask", "none") and not note.get("did"):
            self._unheard(job["text"], note.get("error") or turn["error"] or "알아듣지 못함")
        return self._after(turn)

    def _after(self, turn: dict) -> dict:
        """입력 하나가 끝났다. 기다린 시간을 다시 세고, 알릴 일을 알리고, 적어 둘 것을 적는다."""
        table = self.table
        self._last, self._nudged = self._clock(), False
        if table is not None:
            self._record(table, turn)
        return turn

    def _record(self, table: Table, turn: dict) -> None:
        seen = self._seen.setdefault(table.number, {"staff": 0, "pays": 0, "shown": 0})
        for call in table.staff_calls[seen["staff"]:]:
            self.notifier.send("staff_call", table.number, call["reason"])
            self._event("staff_call", table.number, call["reason"])
        seen["staff"] = len(table.staff_calls)
        if self.on_shown is not None:
            for look in table.shown[seen["shown"]:]:
                self._safely(self.on_shown, table.number, look)
        seen["shown"] = len(table.shown)
        order = table.order
        if turn["in"] == "start":
            seen["pays"] = 0
        if order is None or turn["in"] != "pay":
            return
        for payment in order.payments[seen["pays"]:]:
            method = METHODS.get(payment.method, {}).get("ko", payment.method)
            if payment.status == APPROVED:
                left = order.remaining()
                text = f"{won(payment.amount)} {method}" + (f", 남은 돈 {won(left)}" if left else ", 모두 받음")
                self.notifier.send("paid", table.number, text, amount=payment.amount, method=payment.method, remaining=left)
            else:
                self.notifier.send("pay_failed", table.number, f"{won(payment.amount)} {method}: {payment.status}",
                                   amount=payment.amount, method=payment.method, status=payment.status)
            self._event("pay", table.number, payment.status)
        seen["pays"] = len(order.payments)
        if order.status == PAID and self.on_done is not None:
            self._safely(self.on_done, order)

    def _unheard(self, text: str, why: str) -> None:
        self.unheard.append({"text": text, "why": str(why)})
        del self.unheard[:-200]

    def _event(self, kind: str, table: int | None, note: str = "") -> None:
        self.events.append({"at": time.strftime("%H:%M:%S"), "kind": kind, "table": table, "note": note})
        del self.events[:-200]

    def _safely(self, fn: Callable, *args) -> None:
        try:
            fn(*args)
        except Exception as error:  # 적어 두지 못해도(데이터베이스가 꺼짐) 주문은 이어진다
            self._event("not_saved", self.at, type(error).__name__)

    def _face(self, mood: str, notice: str) -> Screen:
        spec = basic("face", self.menu)
        spec["parts"] = [{"part": "face", "mood": mood}, {"part": "notice", "text": notice}]
        if not check_spec(spec, self.menu, None)["pass"]:
            spec = basic("face", self.menu)
        return fill(spec, self.menu, None)

    def _waiting(self, table: Table) -> Screen:
        """AI를 기다리는 동안의 화면. 합계와 직원 호출은 그대로 있고, 그만 찾거나 메뉴판으로 갈 수 있다."""
        en = table.lang == "en"
        order = table.order if table.order is not None and table.order.status not in (PAID, CANCELLED) else None
        spec = {"screen": "ask", "style": {"lang": table.lang},
                "parts": [{"part": "ask", "question": WORDS["looking"][en], "answers": [WORDS["stop"][en], WORDS["to_menu"][en]]}]}
        if check_spec(spec, self.menu, order)["pass"]:
            return fill(spec, self.menu, order)
        return self._face("idle", WORDS["looking"][en])

