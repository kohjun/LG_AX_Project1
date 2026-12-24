"""화면(Streamlit)이 함께 쓰는 홀 하나. 브라우저 창이 여럿이어도 로봇과 주문은 하나다.

여기서 지금까지 만든 것을 모두 잇는다: 메뉴판(데이터베이스, 꺼져 있으면 파일), 홀과 가상 로봇, 테이블, 화면 제작과 AI,
가상 결제, 알림(n8n, 꺼져 있으면 알림함에 바로), 기록(데이터베이스).
데이터베이스, AI, n8n 가운데 어느 것이 없어도 나머지로 돈다.

환경 변수 ORDER_ROBOT_DB를 off로 두면 데이터베이스를 쓰지 않는다(시험, 또는 기록 없이 돌려 볼 때).
"""

from __future__ import annotations

import os
import threading
import urllib.request

import streamlit as st

import check
from core.floor import PATIENCE, Floor
from core.menu import Menu, MenuError
from core.notify import Notifier
from core.pay import APPROVED, VirtualPay
from maker.make import Maker
from maker.model import Cached, connected

TABLES = (1, 2, 3)


class Hall:
    def __init__(self, *, conn="auto", model="auto", webhook: str | None = None, **floor_options):
        """conn과 model은 넘기지 않으면 이 컴퓨터에 있는 것을 찾아 쓴다. None을 넘기면 없이 돈다. webhook은 n8n의 주소."""
        self.lock = threading.RLock()  # 창이 여럿이어도 홀은 한 번에 한 가지 일만 한다
        self.conn, self.db_error = self._connect() if conn == "auto" else (conn, None)
        self.menu = self._load_menu()
        if model == "auto":
            model = connected(wait=PATIENCE * 2)
        self.model = Cached(model) if model is not None else None  # 같은 물음이면 받아 둔 답을 다시 쓴다
        self.ai = f"{model.name}({getattr(model, 'effort', '')})".replace("()", "") if model is not None else None
        self.gateway = VirtualPay()
        self.pay_next = APPROVED
        self.clock_error = None
        self.notifier = Notifier(webhook, inbox=self._inbox)
        self.floor = Floor(
            self.menu, tables=TABLES, maker=Maker(self.model), notifier=self.notifier, gateway=self.gateway,
            on_done=self._save_order, on_shown=self._save_screen, **floor_options,
        )

    # 데이터베이스. 꺼져 있으면 conn이 None이고, 적는 일은 건너뛴다

    def _connect(self):
        if os.environ.get("ORDER_ROBOT_DB", "").strip().lower() == "off":
            return None, "ORDER_ROBOT_DB=off"
        try:
            from core import db

            conn = db.connect()
            db.setup(conn)  # 없는 표만 만든다
            return conn, None
        except Exception as error:
            return None, str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__

    def _load_menu(self) -> Menu:
        if self.conn is not None:
            from core import db

            try:
                return db.load_menu(self.conn)
            except Exception:  # 메뉴판이 아직 없다. 예시 메뉴판을 넣는다
                menu = Menu.from_file()
                try:
                    db.save_menu(self.conn, menu)
                except Exception:
                    pass
                return menu
        return Menu.from_file()

    def _db(self, work, default=None):
        """데이터베이스 일 하나. 꺼져 있거나 끊기면 default."""
        if self.conn is None:
            return default
        from core import db

        with self.lock:
            try:
                return work(db, self.conn)
            except Exception as error:
                self.db_error = type(error).__name__
                return default

    def _save_order(self, order) -> None:
        self._db(lambda db, conn: db.save_order(conn, order))

    def _save_screen(self, table: int, look: dict) -> None:
        self._db(lambda db, conn: db.log_screen(conn, table, look["spec"], look["pass"], look["fails"]))

    # 알림

    def _inbox(self, note: dict) -> None:
        """n8n을 거치지 않은 알림이 오는 곳. 알림함에 넣고, 메뉴가 바뀐 것이면 n8n이 하던 일(검사해서 알림)을 여기서 한다."""
        self._db(lambda db, conn: db.add_alert(conn, note, "direct"))
        if note["kind"] == "menu_changed":
            result = self.check()
            self.notifier.send("screen_check", None, result["text"], passed=result["pass"], failed=result["failed_count"])

    def alerts(self, limit: int = 50) -> list[dict]:
        rows = self._db(lambda db, conn: db.alerts(conn, limit))
        if rows is not None:
            return rows
        return [{"id": None, "at": note["at"], "kind": note["kind"], "table_no": note["table"], "text": note["text"],
                 "facts": note["facts"], "via": note["via"]} for note in reversed(self.notifier.recent[-limit:])]

    # 가게 주인이 하는 일

    def check(self) -> dict:
        """지금 메뉴판(다음 손님부터 쓸 것)으로 기본 화면을 모두 그려 검사한다."""
        from hook import summary

        with self.lock:
            result = check.run(self.menu)
        return {**summary(result), "rows": result["rows"]}

    def change_menu(self, changes: dict[str, dict]) -> list[str]:
        """메뉴의 값과 품절을 바꾼다. changes는 {메뉴 번호: {"price": 9500, "sold_out": True}}. 바꾼 것을 글로 돌려준다."""
        with self.lock:
            menu = Menu(self.menu.to_dict())
            told = []
            for menu_id, change in changes.items():
                item = menu.get(menu_id)
                if "price" in change and change["price"] != item.price:
                    menu.set_price(menu_id, change["price"])
                    self._db(lambda db, conn: db.set_price(conn, menu_id, change["price"]))
                    told.append(f"{item.name_ko} 값 {item.price:,}원 → {change['price']:,}원")
                if "sold_out" in change and bool(change["sold_out"]) != item.sold_out:
                    menu.set_sold_out(menu_id, change["sold_out"])
                    self._db(lambda db, conn: db.set_sold_out(conn, menu_id, change["sold_out"]))
                    told.append(f"{item.name_ko} {'품절' if change['sold_out'] else '다시 팖'}")
            if told:
                self.menu = menu
                self.floor.set_menu(menu)
                self.notifier.send("menu_changed", None, ", ".join(told), count=len(told))
            return told

    def set_pay_next(self, status: str) -> None:
        """가상 결제 창구가 다음부터 어떻게 답할지."""
        with self.lock:
            self.gateway.plan(then=status)
            self.pay_next = status

    def send_unheard(self) -> int:
        """알아듣지 못한 말을 모아 알림으로 보낸다. 손님이 누구인지는 들어 있지 않다."""
        with self.lock:
            says = [each["text"] for each in self.floor.unheard]
            if says:
                self.notifier.send("unheard", None, f"알아듣지 못한 말 {len(says)}개", says=says[-50:])
                self.floor.unheard.clear()
            return len(says)

    def tick(self) -> dict:
        with self.lock:
            return self.floor.tick()

    def keep_time(self, every: float = 0.5) -> threading.Event:
        """어느 화면이 열려 있든, 아무 화면도 열려 있지 않든 로봇의 시간이 흐르게 한다. 돌려준 것을 set()하면 멈춘다."""
        stop = threading.Event()

        def loop() -> None:
            while not stop.wait(every):
                try:
                    self.tick()
                except Exception as error:  # 한 번 틀어져도 시계는 멈추지 않는다
                    self.clock_error = f"{type(error).__name__}: {error}"

        threading.Thread(target=loop, name="hall-clock", daemon=True).start()
        return stop


N8N = "http://127.0.0.1:5680"  # docker-compose.yml에서 이 컴퓨터에만 열어 둔 자리


def find_webhook(n8n: str = N8N, wait: float = 0.5) -> str:
    """알림을 보낼 n8n의 주소. ORDER_ROBOT_WEBHOOK에 적혀 있으면 그것(off면 쓰지 않음), 없으면 이 컴퓨터의 n8n이 켜져 있을 때 그 주소."""
    asked = os.environ.get("ORDER_ROBOT_WEBHOOK", "").strip()
    if asked:
        return "" if asked.lower() == "off" else asked
    try:
        with urllib.request.urlopen(n8n + "/healthz", timeout=wait) as answer:
            return n8n + "/webhook/order-robot" if answer.status == 200 else ""
    except (OSError, ValueError):
        return ""


@st.cache_resource(show_spinner="홀을 여는 중입니다")
def hall() -> Hall:
    """이 프로그램에 하나뿐인 홀."""
    opened = Hall(webhook=find_webhook())
    opened.keep_time()
    if opened.notifier.url:  # n8n이 메뉴가 바뀐 뒤에 부를 검사 창구도 함께 연다
        import hook

        hook.serve_in_background()
    return opened


__all__ = ["Hall", "MenuError", "TABLES", "find_webhook", "hall"]
