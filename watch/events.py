"""세탁기를 쓴 기록 한 줄. 기능이 돈 결과와 고객이 한 일이다(계획서 5절).

신호 찾기(watch.signals)는 이 기록만 본다. 화면에서 생긴 것이든 가상 고객의 생활에서 생긴 것이든 모양이 같다.
시각은 세탁기의 달력과 시계로 적는다. 가상 세탁기는 하룻밤을 바로 건너뛰므로 진짜 시계와 다르다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from core.washer import LEFT_OPEN, LOCKED, OPENED, Washer

ON = "켬"  # 기능을 세탁기에 넣음
RAN = "돌림"  # 한 번 돌린 결과
DOOR = "문 엶"  # 돌리는 도중에 문을 열었거나 잠긴 문을 열려고 함
SET = "값 바꿈"  # 기능이 정한 값을 본체에서 다른 값으로 맞춤
OFF = "되돌림"  # 넣은 기능을 뺌
KINDS = (ON, RAN, DOOR, SET, OFF)
WORK = {"wash", "rinse", "spin", "tumble"}  # 빨래를 다루는 일. 기다림은 아니다
DOORS = ("door_open", "door_close")


@dataclass(frozen=True)
class Event:
    kind: str
    when: datetime  # 세탁기의 달력과 시계로 언제
    feature: str = ""  # 꾸러미 이름. 기본 코스로 돌렸으면 빈 글
    version: int = 0
    run: datetime | None = None  # 어느 번에 일어난 일인가(그 번을 시작한 때). 켬과 되돌림에는 없다
    detail: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"모르는 기록: {self.kind}")


def of_run(
    washer: Washer, day: date, feature: str = "", version: int = 0, course: str = "", tried: Sequence[int] = ()
) -> list[Event]:
    """한 번 돌린 가상 세탁기에서 기록을 뽑는다.

    day는 시작한 날이다. tried는 잠긴 문을 열려고 한 때(시작 후 몇 분)로, 화면이 문을 열어 주지 않아 세탁기까지 가지 않은 것을 넘긴다.
    문을 연 것은 그 뒤에도 빨래를 다루는 일이 남아 있었을 때만 적는다. 다 끝난 뒤에 연 것은 그냥 꺼낸 것이다.
    """
    scene = washer.scene
    start = datetime.combine(day, time(scene.hour))
    which = {"feature": feature, "version": version, "run": start}
    came = [[minute, name] for minute, name in scene.events if name in DOORS]
    came += [pair for minute in tried for pair in ([minute, "door_open"], [minute + 1, "door_close"])]  # 열려고 했다가 돌아선 것
    ran = {
        "course": course,
        "state": washer.state,
        "minutes": washer.minute,  # 실제로 걸린 시간
        "planned": washer.planned,  # 아무 일도 없었으면 걸렸을 시간
        "work": washer.planned - washer.planned_wait,  # 그 가운데 기다림을 뺀 시간. 기다림을 모두 없애면 이만큼 걸린다
        # 그 번의 형편. 고친 버전을 같은 형편에서 다시 돌려 볼 때 쓴다(watch.replay). 멈춤 버튼이나 고장은 다시 돌려 볼 일이 아니라 뺀다
        "start": {"hour": scene.hour, "weekday": scene.weekday, "load_kg": scene.load_kg, "events": sorted(came)},
        "hand": dict(washer.hand),
    }
    events = [Event(RAN, start, **which, detail=ran)]
    for button, value in washer.hand.items():
        if washer.own.get(button):  # 기능이 정한 값과 같게 맞췄으면 바꾼 것이 아니다
            events.append(Event(SET, start, **which, detail={"what": button, "to": value, "was": list(washer.own[button])}))
    doors = [(minute, text == LOCKED) for minute, text in washer.notes if text in (OPENED, LOCKED)]
    doors += [(minute, True) for minute in tried]
    for minute, locked in sorted(doors):
        if locked or _unfinished(washer, minute):
            events.append(Event(DOOR, start + timedelta(minutes=minute), **which, detail={"locked": locked, "minute": minute}))
    return events


def _unfinished(washer: Washer, minute: int) -> bool:
    """문을 연 뒤에도 빨래를 다루는 일을 했거나, 문이 열려 있어 하지 못했는가."""
    later = any(step.start >= minute and step.action in WORK for step in washer.steps)
    return later or (washer.state == "ERROR" and washer.reason == LEFT_OPEN)
