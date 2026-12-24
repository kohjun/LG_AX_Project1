"""고칠 때가 됐다는 신호를 사용 기록에서 찾는다. AI가 아니라 평범한 규칙이다(계획서 5절).

    신호            기록에서 보이는 모습                               제안할 것
    시각이 어긋남    다 끝나기 전에 문을 여는 것이 버릇이 됨              끝나는 시각을 앞당김
    손으로 바꿈      기능이 정한 값을 본체에서 바꾸는 것이 버릇이 됨        바꾼 값을 기능에 넣음
    되돌림          켠 지 7일 안에 되돌림                              까닭을 한 번 묻고 다시 만듦

버릇으로 보는 조건은 RULE이다: 이레 넘게 이어졌고, 그동안 돌린 것의 3분의 2 넘게에서 그랬고, 요즘도 그런다.
계획서의 처음 규칙은 '세 번 이어서'(PLAN)였다. 며칠만 달라졌다 돌아오는 고객에게 괜한 신호를 내서, 연습용 가상 고객으로 견준 뒤 바꿨다.
왜 제안했는지 날짜와 횟수로 보여 줄 수 있게, 신호마다 근거가 된 때(seen)와 언제부터 몇 번 가운데 몇 번인지를 함께 준다.
여기서는 신호만 찾는다. 새 버전을 만들고 고객에게 묻는 일은 다른 곳에서 한다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from core.limits import Blocked
from core.washer import HAND, LIMITS
from watch.events import DOOR, OFF, ON, RAN, SET, Event

SOON = timedelta(days=7)  # 켠 지 이만큼 안에 되돌렸으면 신호다
RECENT = timedelta(days=14)  # 이보다 오래된 되돌림은 다시 꺼내지 않는다
STEP = 10  # 맞출 시각은 10분 단위로 내린다. 6시 35분에 열었으면 6시 30분

LATE, BY_HAND, UNDONE = "시각이 어긋남", "손으로 바꿈", "되돌림"


@dataclass(frozen=True)
class Rule:
    """돌릴 때마다 보이는 일(문을 일찍 엶, 값을 손으로 바꿈)을 언제 버릇으로 볼 것인가.

    버릇이 시작된 번은, 그때부터 지금까지 돌린 것 가운데 share 이상에서 그 일이 보인 가장 이른 번이다.
    """

    times: int = 3  # 그 뒤로 적어도 이만큼 보였고
    share: tuple[int, int] = (1, 1)  # 그 뒤로 돌린 것 가운데 이만큼(분자, 분모) 이상에서 보였고
    days: int = 0  # 처음 보인 번과 마지막으로 보인 번 사이가 이만큼 이상이고
    lately: int = 0  # 마지막 세 번 가운데 이만큼 이상에서 보였다


PLAN = Rule()  # 계획서의 처음 규칙: 세 번 이어서
RULE = Rule(times=3, share=(2, 3), days=7, lately=2)
"""지금 쓰는 규칙. 조건마다 거르는 것이 다르다.

    days=7      이레 넘게 이어진 것만. 손님이 와 있던 며칠, 출장 간 한 주 같은 잠깐의 딴짓을 거른다
    share=2/3   날마다 꼭 그러지 않아도 된다. 열에 일고여덟 번만 그러는 들쭉날쭉한 버릇도 잡는다
    lately=2    마지막 세 번 가운데 두 번은 그랬어야 한다. 이미 그만둔 버릇을 거른다
"""


@dataclass(frozen=True)
class Signal:
    kind: str
    feature: str
    version: int
    seen: tuple[datetime, ...]  # 근거가 된 때. 날짜와 횟수로 까닭을 말할 때 쓴다
    ask: dict = field(default_factory=dict)  # 어떻게 고치면 되는가

    @property
    def key(self) -> str:
        """같은 신호를 두 번 꺼내지 않으려고 견주는 이름."""
        return "|".join([self.kind, self.feature, str(self.version), str(self.ask.get("what", ""))])


@dataclass
class _Run:
    ran: Event
    doors: list[Event] = field(default_factory=list)
    sets: list[Event] = field(default_factory=list)


def find(events: Sequence[Event], now: datetime, rule: Rule | None = None) -> list[Signal]:
    """적힌 순서대로 준 기록에서 신호를 찾는다. now는 세탁기의 달력으로 지금. rule을 주지 않으면 지금 쓰는 규칙(RULE)으로 본다.

    그 기능의 그 버전을 돌린 것만 이어서 본다. 뺀 기능은 고치자고 하지 않는다. 기본 코스로 돌린 것도 보지 않는다.
    """
    rule = rule or RULE
    runs, off = _read(events)
    signals: list[Signal] = []
    for (feature, version), ran in runs.items():
        if feature and (feature, version) not in off:
            signals += _late(feature, version, ran, rule) + _by_hand(feature, version, ran, rule)
    signals += _undone(events, now)
    return sorted(signals, key=lambda signal: (signal.seen[-1], signal.key))


def _read(events: Sequence[Event]) -> tuple[dict[tuple[str, int], list[_Run]], set[tuple[str, int]]]:
    """기록을 기능과 버전마다, 돌린 번마다 묶는다. 문을 연 것과 값을 바꾼 것은 그 번에 붙인다. 지금 빠져 있는 기능도 함께 준다.

    한 번 돌린 기록은 한꺼번에 적히므로, 같은 때에 시작한 번이 둘이어도 바로 앞에 적힌 번에 붙이면 맞다.
    """
    runs: dict[tuple[str, int], list[_Run]] = {}
    last: dict[tuple, _Run] = {}
    off: set[tuple[str, int]] = set()
    for event in events:
        which = (event.feature, event.version)
        if event.kind == RAN:
            last[(*which, event.run)] = one = _Run(event)
            runs.setdefault(which, []).append(one)
        elif event.kind in (DOOR, SET) and (*which, event.run) in last:
            (last[(*which, event.run)].doors if event.kind == DOOR else last[(*which, event.run)].sets).append(event)
        elif event.kind == OFF:
            off.add(which)
        elif event.kind == ON:
            off.discard(which)
    return runs, off


def _habit(runs: list[_Run], shown: Callable[[_Run], Event | None], rule: Rule) -> tuple[list[tuple[_Run, Event]], int]:
    """지금 이어지고 있는 버릇에서 그 일이 보인 번들과, 버릇이 시작된 뒤로 돌린 횟수. 버릇이 아니면 빈 목록."""
    marks = [shown(run) for run in runs]
    start, hits = None, 0
    for back, mark in enumerate(reversed(marks), 1):  # 뒤에서부터 거슬러 올라가며 시작된 번을 찾는다
        hits += mark is not None
        if mark is not None and hits * rule.share[1] >= back * rule.share[0]:
            start = len(marks) - back
    if start is None:
        return [], 0
    found = [(run, mark) for run, mark in zip(runs[start:], marks[start:]) if mark is not None]
    lasted = found[-1][0].ran.when - found[0][0].ran.when
    lately = sum(1 for mark in marks[-3:] if mark is not None)
    if len(found) < rule.times or lasted < timedelta(days=rule.days) or lately < min(rule.lately, len(marks[-3:])):
        return [], 0
    return found, len(runs) - start


def came_early(ran: Event, doors: Sequence[Event]) -> Event | None:
    """그 번에 빨래가 다 되기 전에 꺼내러 온 기록. 여러 번 열었으면 처음 것.

    일만 하는 데 걸리는 시간도 지나기 전에 연 것은 세지 않는다. 기다림을 다 없애도 그때는 끝나 있을 수 없다.
    """
    work = ran.detail.get("work", 0)
    return next((door for door in doors if door.detail.get("minute", -1) >= work), None)


def _late(feature: str, version: int, runs: list[_Run], rule: Rule) -> list[Signal]:
    """다 끝나기 전에 문을 열었거나 열려고 하는 것이 버릇이 됐다.

    기다림을 줄이면 그때까지 끝낼 수 있었던 것만 센다. 빨래를 다 돌리기에도 모자란 때에 연 것은 시각을 당겨서 고칠 수 없다.
    빨랫감을 더 넣으려고 시작하자마자 연 것이 그렇다. 맞출 시각은 가장 최근 세 번을 보고 정한다.
    """

    found, since = _habit(runs, lambda run: came_early(run.ran, run.doors), rule)
    if not found:
        return []
    early = found[-3:]
    latest = runs[-1].ran
    base = latest.when.hour * 60 + latest.when.minute  # 마지막 번을 시작한 시각에서 얼마나 지나 열었는지로 견준다. 자정을 넘겨도 순서가 맞다
    run, door = min(early, key=lambda pair: (pair[1].when.hour * 60 + pair[1].when.minute - base) % (24 * 60))
    minute = max(run.ran.detail.get("work", 0), door.detail["minute"] - door.when.minute % STEP)
    ask = {
        "by": _clock(run.ran.when + timedelta(minutes=minute)),  # 이때까지 끝나게
        "opened": [_clock(door.when) for _, door in early],
        "ends": _clock(latest.when + timedelta(minutes=latest.detail.get("planned", 0))),  # 지금은 이때 끝난다
        **_count(found, since),
    }
    return [Signal(LATE, feature, version, tuple(door.when for _, door in found), ask)]


def _by_hand(feature: str, version: int, runs: list[_Run], rule: Rule) -> list[Signal]:
    """기능이 정한 값을 본체에서 다른 값으로 맞추는 것이 버릇이 됐다. 맞춘 값이 서로 다르면 가장 자주 맞춘 값을, 그것도 같으면 가장 최근 값을 권한다.

    한계 밖의 값은 세지 않는다. 본체의 버튼으로는 맞출 수 없는 값이고, 여러 번 바꿨다고 한계를 고치지는 않는다.
    """
    signals = []
    for what in HAND:
        found, since = _habit(runs, lambda run: next((one for one in run.sets if one.detail.get("what") == what and _allowed(what, one.detail.get("to"))), None), rule)
        if found:
            values = [one.detail["to"] for _, one in found]
            to = max(values, key=lambda value: (values.count(value), len(values) - values[::-1].index(value)))
            ask = {"what": what, "to": to, "set": values, "was": found[-1][1].detail.get("was", []), **_count(found, since)}
            signals.append(Signal(BY_HAND, feature, version, tuple(run.ran.when for run, _ in found), ask))
    return signals


def _count(found: list[tuple[_Run, Event]], since: int) -> dict:
    """까닭을 날짜와 횟수로 말할 때 쓴다: 언제부터, 몇 번 돌린 가운데 몇 번."""
    return {"since": found[0][0].ran.when.date().isoformat(), "times": len(found), "of": since}


def _undone(events: Sequence[Event], now: datetime) -> list[Signal]:
    """켠 지 7일 안에 뺐다. 그 뒤에 다시 켰으면 신호가 아니다."""
    on: dict[tuple[str, int], datetime] = {}
    found: dict[tuple[str, int], Signal] = {}
    for event in events:
        which = (event.feature, event.version)
        if event.kind == ON:
            on[which] = event.when
            found.pop(which, None)
        elif event.kind == OFF and which in on and event.when - on[which] <= SOON and now - event.when <= RECENT:
            found[which] = Signal(UNDONE, *which, (on[which], event.when), {"days": (event.when - on[which]).days})
    return list(found.values())


def _allowed(what: str, value: object) -> bool:
    action, name = HAND[what]
    try:
        LIMITS[action][name].check(value)
    except Blocked:
        return False
    return True


def _clock(when: datetime) -> str:
    return f"{when.hour:02d}:{when.minute:02d}"
