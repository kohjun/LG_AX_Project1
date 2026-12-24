"""알림. 직원 호출, 결제 결과, 메뉴가 바뀐 일을 가게 사람에게 알린다.

    notifier = Notifier()                       주소는 환경 변수 ORDER_ROBOT_WEBHOOK(n8n의 webhook)
    notifier.send("staff_call", table=3, text="손님이 화면에서 부름")

주소가 있으면 n8n에 보내고, n8n이 받아서 알림함에 넣거나 다른 곳(메신저 등)으로 넘긴다.
주소가 없거나 n8n에 닿지 못하면 알림함(inbox)에 바로 넣는다. 그래서 n8n이 꺼져 있어도 알림은 사라지지 않는다.
보내는 일은 다른 줄기에서 한다. 손님의 터치가 알림 때문에 느려지면 안 된다.

알림에는 테이블 번호와 일어난 일만 넣는다. 손님의 말, 카드 번호 같은 것은 넣지 않는다.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Callable

KINDS = {
    "staff_call": "직원 호출",
    "paid": "결제 완료",
    "pay_failed": "결제 실패",
    "stuck": "로봇이 떠나지 못함",
    "menu_changed": "메뉴가 바뀜",
    "screen_check": "기본 화면 검사",
    "unheard": "못 알아들은 말",
}
WAIT = 2.0  # n8n의 답을 기다리는 시간(초)
KEEP = 200  # 화면에 보여 주려고 기억해 두는 알림 수


def webhook() -> str:
    return os.environ.get("ORDER_ROBOT_WEBHOOK", "").strip()


def _post(url: str, body: dict, wait: float) -> None:
    request = urllib.request.Request(
        url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"}, method="POST",
    )
    with urllib.request.urlopen(request, timeout=wait) as answer:
        answer.read()


class Notifier:
    def __init__(
        self,
        url: str | None = None,
        *,
        inbox: Callable[[dict], None] | None = None,
        post: Callable[[str, dict, float], None] = _post,
        wait: float = WAIT,
        background: bool = True,
    ):
        self.url = webhook() if url is None else url
        self.inbox = inbox  # 알림함에 넣는 일. 없으면 기억만 해 둔다
        self._post, self.wait, self.background = post, wait, background
        self.recent: list[dict] = []  # 보낸 알림. 새것이 뒤
        self._lock = threading.Lock()
        self._jobs: list[threading.Thread] = []

    def send(self, kind: str, table: int | None = None, text: str = "", **facts) -> dict:
        """알림 하나를 보낸다. 기다리지 않고 바로 돌아온다. via는 "n8n", "direct"(바로 넣음), "sending"(보내는 중)."""
        if kind not in KINDS:
            raise ValueError(f"모르는 알림 {kind!r}")
        note = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": kind, "title": KINDS[kind],
            "table": table, "text": text, "facts": facts, "via": "sending" if self.url else "direct", "error": None,
        }
        with self._lock:
            self.recent.append(note)
            del self.recent[:-KEEP]
        if not self.url:
            self._keep(note)
        elif self.background:
            job = threading.Thread(target=self._deliver, args=(note,), daemon=True)
            self._jobs.append(job)
            job.start()
        else:
            self._deliver(note)
        return note

    def wait_all(self, timeout: float = 5.0) -> None:
        """보내던 알림이 끝나기를 기다린다. 시험과 프로그램을 끌 때 쓴다."""
        jobs, self._jobs = self._jobs, []
        for job in jobs:
            job.join(timeout)

    def _deliver(self, note: dict) -> None:
        body = {key: note[key] for key in ("at", "kind", "title", "table", "text", "facts")}
        try:
            self._post(self.url, body, self.wait)
            note["via"] = "n8n"
        except (urllib.error.URLError, OSError, ValueError) as error:  # n8n이 꺼져 있다. 알림함에 바로 넣는다
            note["via"], note["error"] = "direct", type(error).__name__
            self._keep(note)

    def _keep(self, note: dict) -> None:
        if self.inbox is None:
            return
        try:
            self.inbox(note)
        except Exception as error:  # 알림함(데이터베이스)이 꺼져 있어도 주문은 이어진다
            note["error"] = f"알림함에 넣지 못함: {type(error).__name__}"
