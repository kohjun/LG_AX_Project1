"""예전 것과 견주기. 고친 버전을 권하기 전에 옛 버전과 나란히 돌려, 고치려던 것은 고쳐졌고 나머지는 그대로인지 본다(계획서 5절).

돌려 보는 형편은 두 가지다.
    옛 장면     옛 버전이 세탁기에 들어갈 때 통과한 장면의 시작 형편
    지난 나날   최근 14일에 고객이 실제로 돌린 형편(시작 시각, 요일, 무게, 문 여닫음, 본체에서 맞춘 값)

신호마다 그대로여야 하는 것이 다르다.
    시각이 어긋남   하는 일과 값과 순서가 같고, 어느 형편에서도 더 늦게 끝나지 않는다. 고객이 돌린 날에는 맞추려던 시각까지 끝난다
    손으로 바꿈     옛 버전을 본체에서 그 값으로 맞추고 돌린 것과 똑같이 돈다
    되돌림         견줄 것이 없다. 고객이 싫다고 뺀 것과 같아야 할 까닭이 없다

AI를 쓰지 않는다. 가상 세탁기에서 두 코드를 돌려 본 결과만 본다. 잠긴 한계는 여기서도 가상 세탁기가 지킨다.
한계를 넘는 코드는 돌다가 멈추고, 멈춘 것은 옛 버전과 달라진 것이므로 권하지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from core.checker import load
from core.scenes import read_scene, text_of, work_of
from core.washer import DAY, Scene, Washer
from watch.events import DOOR, RAN, SET, Event, of_run
from watch.signals import BY_HAND, LATE, Signal, came_early

RECENT = timedelta(days=14)  # 이만큼의 지난 나날을 다시 돌려 본다
MOST = 3  # 알려 줄 문제는 이만큼까지. 같은 까닭으로 열 몇 날이 모두 틀리면 다 적어도 새로 알게 되는 것이 없다
NAMES = {"temp": "세탁 물 온도", "rinse": "헹굼 횟수", "spin": "탈수 회전수"}
ANY_DAY = date(2000, 1, 1)  # 다시 돌려 본 것은 달력에 없는 날이다. 그 안에서 무슨 일이 있었는지만 본다


@dataclass(frozen=True)
class Case:
    """나란히 돌려 볼 형편 하나."""

    title: str
    scene: Scene
    hand: dict
    lived: bool = False  # 고객이 실제로 돌린 것인가. 아니면 옛 장면이다


@dataclass(frozen=True)
class Verdict:
    problems: tuple[str, ...] = ()  # 권하면 안 되는 까닭. 없으면 권해도 된다
    runs: int = 0  # 최근에 고객이 돌린 번
    before: int = 0  # 그 가운데 신호가 된 일이 보인 번
    after: int = 0  # 고친 버전이었다면 보였을 번

    @property
    def ok(self) -> bool:
        return not self.problems


def cases(scenes: Sequence[dict], events: Sequence[Event], feature: str, version: int, now: datetime) -> list[Case]:
    """옛 장면의 시작 형편과, 최근에 그 기능의 그 버전을 돌린 형편."""
    found = [Case(f"옛 장면 '{scene.get('title')}'", read_scene(scene)[0], {}) for scene in scenes]
    for event in events:
        start = event.detail.get("start")
        if event.kind != RAN or (event.feature, event.version) != (feature, version) or not start:
            continue
        if not now - RECENT <= event.when <= now:
            continue
        scene = Scene(start["hour"], start["weekday"], start["load_kg"], tuple((minute, name) for minute, name in start["events"]))
        title = f"{event.when.month}월 {event.when.day}일 {event.when.hour}시에 돌린 빨래"
        found.append(Case(title, scene, dict(event.detail.get("hand", {})), lived=True))
    return found


def judge(signal: Signal, old: str, new: str, scenes: Sequence[dict], events: Sequence[Event], now: datetime) -> Verdict:
    """old를 new로 바꾸자고 권해도 되는가. 둘 다 검사기를 통과한 코드여야 한다. scenes는 old가 통과한 장면이다."""
    if signal.kind not in (LATE, BY_HAND):
        return Verdict()
    before, after = load(old), load(new)
    todo = cases(scenes, events, signal.feature, signal.version, now)
    lived = [case for case in todo if case.lived]
    if not lived:
        return Verdict(("최근 14일에 이 기능을 돌린 기록이 없어 견줄 수 없음",))
    problems = (_late if signal.kind == LATE else _by_hand)(signal, before, after, [case for case in todo if not case.lived])
    problems += (_late if signal.kind == LATE else _by_hand)(signal, before, after, lived)[:1]  # 지난 나날은 같은 까닭으로 여러 날이 틀린다. 하나만 든다
    was, will = (sum(_shows(signal, feature, case) for case in lived) for feature in (before, after))
    if will >= was:
        problems.append(f"최근에 돌린 {len(lived)}번 가운데 {was}번 보인 일이 고친 뒤에도 {will}번 보임")
    return Verdict(tuple(problems[:MOST]), len(lived), was, will)


def _late(signal: Signal, old: Callable, new: Callable, todo: Sequence[Case]) -> list[str]:
    """기다림만 달라졌는가. 문을 여닫는 일이 없을 때로 견준다. 문을 열어 둬서 멈춘 것까지 섞이면 무엇이 달라졌는지 알 수 없다."""
    by = _minutes(signal.ask["by"])
    problems = []
    for case in todo:
        calm = replace(case.scene, events=())
        a, b = Washer(calm, case.hand).run(old), Washer(calm, case.hand).run(new)
        need = max((by - calm.hour * 60) % DAY, a.planned - a.planned_wait)  # 일만 하는 데 걸리는 시간보다 더 당길 수는 없다
        if b.state != a.state:
            problems.append(f"{case.title}: 예전에는 {a.state}로 끝났는데 고친 것은 {b.state}로 끝남({b.reason})")
        elif _did(a) != _did(b) or _told(a) != _told(b):
            problems.append(f"{case.title}: 기다림 말고는 그대로여야 하는데 하는 일이 달라짐. 예전: {_story(a)} / 고친 것: {_story(b)}")
        elif b.minute > a.minute:
            problems.append(f"{case.title}: 예전에는 {_when(a, a.minute)}에 끝났는데 고친 것은 {_when(b, b.minute)}에 끝나 더 늦음")
        elif case.lived and a.minute > need and b.minute > need:
            problems.append(f"{case.title}: {_when(a, need)}까지 끝나야 하는데 {_when(b, b.minute)}에 끝남")
    return problems


def _by_hand(signal: Signal, old: Callable, new: Callable, todo: Sequence[Case]) -> list[str]:
    """옛 버전을 본체에서 그 값으로 맞추고 돌린 것과 똑같이 도는가. 고객이 지금까지 손으로 해 온 것이 바로 그것이다."""
    what, to = signal.ask["what"], signal.ask["to"]
    problems = []
    for case in todo:
        a = Washer(case.scene, {what: to, **case.hand}).run(old)
        b = Washer(case.scene, case.hand).run(new)
        if _trace(a) != _trace(b):
            problems.append(
                f"{case.title}: 예전 것을 본체에서 {NAMES[what]} {to:g}(으)로 맞추고 돌린 것과 같아야 하는데 다름. 그렇게 돌린 것: {_story(a)} / 고친 것: {_story(b)}"
            )
    return problems


def _shows(signal: Signal, feature: Callable, case: Case) -> bool:
    """이 형편에서 이 코드를 돌리면 신호가 된 그 일이 생기는가."""
    events = of_run(Washer(case.scene, case.hand).run(feature), ANY_DAY)
    if signal.kind == LATE:
        return came_early(events[0], [event for event in events if event.kind == DOOR]) is not None
    return any(event.kind == SET and event.detail["what"] == signal.ask["what"] for event in events)


def _did(washer: Washer) -> list[tuple]:
    """한 일과 값, 걸린 시간. 언제 했는지는 뺀다."""
    return [(work["do"], work["value"], work["minutes"]) for work in work_of(washer)]


def _told(washer: Washer) -> list[str]:
    """알림을 몇 번 보냈고 소리를 어떻게 했는지. 알림의 글귀는 달라져도 된다."""
    return ["알림" if text.startswith("알림: ") else text for _, text in washer.notes if text.startswith(("알림: ", "소리 "))]


def _trace(washer: Washer) -> tuple:
    """언제 무엇을 했는지 전부."""
    steps = [(step.start, step.end, step.action, step.value) for step in washer.steps]
    notes = [(minute, "알림" if text.startswith("알림: ") else text) for minute, text in washer.notes if text.startswith(("알림: ", "소리 "))]
    return washer.state, steps, notes


def _story(washer: Washer) -> str:
    """한 번 돌린 것을 한 줄로. 예: 22:00 헹굼 2번, 22:24 탈수 400 5분, 07:00 탈수 1200 8분, 07:08 끝"""
    parts = [f"{_when(washer, work['start'])} {text_of(work)}" for work in work_of(washer)]
    end = "끝" if washer.state == "END" else f"{washer.state}로 멈춤({washer.reason})"
    return ", ".join([*parts, f"{_when(washer, washer.minute)} {end}"])


def _when(washer: Washer, minute: int) -> str:
    return washer.clock(minute) + (" (하루 뒤)" if minute >= DAY else "")


def _minutes(clock: str) -> int:
    hour, minute = clock.split(":")
    return int(hour) * 60 + int(minute)
