"""가상 로봇. 부른 차례, 이동, 도착을 시간으로 흉내 낸다.

화면 소프트웨어가 로봇과 만나는 곳은 둘이다.

    robot.go_to(table)      다음 테이블로 가라고 알린다
    robot.on_arrived(fn)    도착하면 fn(table)을 부른다

실제 로봇에 올릴 때는 이 둘만 바꾼다. 실제 로봇의 개발 도구는 확인하지 않았다.
가상 로봇은 스스로 움직이지 않는다. tick()을 부를 때마다 그동안 흐른 시간만큼 나아간다.

    robot = Robot(travel=4.0)
    robot.on_arrived(lambda table: ...)
    robot.call(3)           3번 테이블이 불렀다. 차례에 넣는다
    robot.tick()            쉬고 있으면 차례의 맨 앞으로 떠나고, 가는 중이면 다 왔는지 본다
    robot.done()            그 테이블의 일을 마쳤다. 다음 tick()에 다음 테이블로 떠난다
"""

from __future__ import annotations

import time
from typing import Callable

IDLE, MOVING, SERVING = "idle", "moving", "serving"  # 대기, 이동, 테이블 앞
TRAVEL = 4.0  # 테이블 사이를 가는 데 걸리는 시간(초). 가정이다


class RobotError(Exception):
    """로봇에게 지금 할 수 없는 일을 시켰다."""


class Robot:
    def __init__(self, *, travel: float = TRAVEL, clock: Callable[[], float] = time.monotonic):
        self.travel, self._clock = travel, clock
        self.status = IDLE
        self.table: int | None = None  # 가고 있거나 앞에 서 있는 테이블
        self.queue: list[int] = []  # 부른 차례
        self.served = 0  # 지금까지 다녀온 테이블 수
        self._arrive_at = 0.0
        self._listeners: list[Callable[[int], None]] = []

    # 화면 소프트웨어와 만나는 곳

    def go_to(self, table: int) -> None:
        """그 테이블로 떠난다. 차례에 있었다면 차례에서 뺀다."""
        if self.status != IDLE:
            raise RobotError(f"지금은 떠날 수 없음({self.status})")
        if table in self.queue:
            self.queue.remove(table)
        self.status, self.table = MOVING, table
        self._arrive_at = self._clock() + self.travel

    def on_arrived(self, fn: Callable[[int], None]) -> None:
        self._listeners.append(fn)

    # 가상 식당이 쓰는 것

    def call(self, table: int) -> int:
        """테이블이 로봇을 불렀다. 몇 번째 차례인지 돌려준다. 이미 가고 있거나 와 있으면 0."""
        if table == self.table:
            return 0
        if table not in self.queue:
            self.queue.append(table)
        return self.queue.index(table) + 1

    def done(self) -> None:
        """테이블 앞에서 할 일을 마쳤다."""
        if self.status != SERVING:
            raise RobotError(f"테이블 앞이 아님({self.status})")
        self.status, self.table = IDLE, None
        self.served += 1

    def tick(self) -> str | None:
        """시간이 흐른 만큼 나아간다. 일어난 일을 돌려준다: "left"(떠남), "arrived"(도착), 없으면 None."""
        if self.status == MOVING and self._clock() >= self._arrive_at:
            self.status = SERVING
            for fn in self._listeners:
                fn(self.table)
            return "arrived"
        if self.status == IDLE and self.queue:
            self.go_to(self.queue[0])
            return "left"
        return None

    def eta(self) -> float:
        """도착까지 남은 시간(초). 가는 중이 아니면 0."""
        return max(0.0, self._arrive_at - self._clock()) if self.status == MOVING else 0.0

    def state(self) -> dict:
        return {"status": self.status, "table": self.table, "queue": list(self.queue), "eta": round(self.eta(), 1),
                "served": self.served}
