"""가상 세탁기.

AI를 전혀 모르는 평범한 코드다. 온도, 회전수, 누수 멈춤 같은 안전 한계는 모두 이 파일에 있고
기능 코드는 Controls에 있는 동작만 쓸 수 있다. 상태 이름은 LG ThinQ Connect를 따른다.
시간은 실제로 기다리지 않고 건너뛰므로 하룻밤도 바로 끝난다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from core.limits import Blocked, Limit

DAYS = "월화수목금토일"
DAY = 24 * 60
MAX_MINUTES = 30 * 60  # LG 형식에서 남은 시간은 30시간까지만 적을 수 있다
MAX_STEPS = 200
RINSE_MINUTES = 12  # 가정: 헹굼 한 번에 걸리는 시간

LOCKED_STATES = {"RUNNING", "RINSING", "SPINNING"}  # 이 상태에서는 문이 잠긴다
STOP_EVENTS = {
    "leak": ("ERROR", "물이 새서 멈춤"),
    "overheat": ("ERROR", "과열되어 멈춤"),
    "stop_button": ("PAUSE", "본체 정지 버튼으로 멈춤"),
}
EVENTS = set(STOP_EVENTS) | {"door_open", "door_close"}
OPENED = "문이 열림"  # 문이 열렸을 때 남기는 메모
LOCKED = "도는 중이라 문이 열리지 않음"  # 잠긴 문을 열려고 했을 때 남기는 메모
LEFT_OPEN = "문이 열려 있어 돌리지 않음"  # 문을 열어 둔 채로는 돌리지 않는다

LIMITS = {
    "wash": {"minutes": Limit("세탁 시간", 1, 120), "temp": Limit("물 온도", 20, 95, whole=False)},
    "rinse": {"times": Limit("헹굼 횟수", 1, 5)},
    "spin": {"rpm": Limit("회전수", 200, 1400, whole=False), "minutes": Limit("탈수 시간", 1, 15)},
    "tumble": {"minutes": Limit("통 돌리기 시간", 1, 10)},
    "wait_minutes": {"minutes": Limit("기다리는 시간", 0, DAY)},
    "wait_until": {"hour": Limit("시각", 0, 23)},
}
# 본체에서 맞출 수 있는 값: 버튼 이름 → (동작, 값의 이름). 본체에서 맞춘 값이 기능이 정한 값보다 먼저다
HAND = {"temp": ("wash", "temp"), "rinse": ("rinse", "times"), "spin": ("spin", "rpm")}


class Stopped(Exception):
    """안전장치나 사람이 세탁기를 멈췄다."""


@dataclass(frozen=True)
class Scene:
    """시험 장면. events는 (시작 후 몇 분, 사건 이름)의 목록이다."""

    hour: int = 14
    weekday: str = "수"
    load_kg: float = 4
    events: tuple[tuple[int, str], ...] = ()

    def __post_init__(self) -> None:
        if not 0 <= self.hour <= 23 or self.weekday not in DAYS or len(self.weekday) != 1:
            raise ValueError("시작 시각이나 요일이 잘못됨")
        for minute, name in self.events:
            if name not in EVENTS or minute < 0:
                raise ValueError(f"모르는 사건: {minute}분 {name}")


@dataclass(frozen=True)
class Step:
    """세탁기가 한 일 하나. 시각은 시작 후 몇 분인지로 적는다."""

    start: int
    end: int
    state: str
    detail: str
    action: str  # Controls의 동작 이름
    value: float | None = None  # 세탁은 온도, 탈수는 회전수


class Washer:
    """세탁기 본체. 한 번 run() 하면 steps, notes, state에 결과가 남는다."""

    def __init__(self, scene: Scene | None = None, hand: Mapping[str, float] | None = None) -> None:
        """hand는 본체에서 맞춘 값(temp, rinse, spin). 기능이 그 동작을 할 때 기능이 정한 값 대신 쓴다."""
        self.scene = scene or Scene()
        self.hand = dict(hand or {})
        if set(self.hand) - set(HAND):
            raise ValueError(f"본체에서 맞출 수 없는 값: {', '.join(sorted(set(self.hand) - set(HAND)))}")
        self.own: dict[str, list[float]] = {}  # 본체 값에 밀려 쓰이지 않은, 기능이 정한 값
        self.state = "INITIAL"
        self.reason = ""
        self.steps: list[Step] = []
        self.notes: list[tuple[int, str]] = []
        self.minute = 0  # 시작 후 지난 시간
        self.planned = 0  # 아무 일도 없을 때 걸리는 시간
        self.planned_wait = 0  # 그 가운데 기다리기만 하는 시간
        self.door_is_open = False
        self.door_was_opened = False
        self._events = sorted(self.scene.events)
        self._count = 0
        self._halt: Exception | None = None

    # 실행 ---------------------------------------------------------------

    def run(self, feature: Callable[[Controls], None]) -> Washer:
        """기능을 처음부터 끝까지 실행한다. 어떤 기능이 와도 예외를 밖으로 내보내지 않는다."""
        if self.state != "INITIAL":
            raise RuntimeError("이미 실행한 세탁기입니다. 새로 만들어 주세요.")
        rehearsal = Washer(replace(self.scene, events=()), self.hand)
        rehearsal._execute(feature)
        self.planned = rehearsal.minute
        self.planned_wait = sum(step.end - step.start for step in rehearsal.steps if step.action == "wait")
        self._execute(feature)
        return self

    def _execute(self, feature: Callable[[Controls], None]) -> None:
        try:
            feature(Controls(self))
            self._ready()
            self.state = "END"
        except (Blocked, Stopped) as error:
            self._stop(self.state if self._halt else "ERROR", error)
        except (Exception, SystemExit) as error:  # 기능 코드의 실수. 세탁기는 멈춘 채로 남는다
            self._stop(self.state if self._halt else "ERROR", Stopped(f"기능 코드 오류: {type(error).__name__}"))

    def _stop(self, state: str, error: Exception) -> None:
        if self._halt is None:
            self._halt = error
            self.notes.append((self.minute, str(error)))
        self.state, self.reason = state, str(self._halt)

    def _halt_now(self, state: str, error: Exception) -> None:
        self._stop(state, error)
        raise error

    # 시계와 사건 ----------------------------------------------------------

    def _ready(self) -> None:
        """멈춘 세탁기는 다시 움직이지 않고, 이미 일어난 사건은 먼저 처리한다."""
        if self._halt:
            raise self._halt
        while self._events and self._events[0][0] <= self.minute:
            self._handle(self._events.pop(0)[1])

    def _handle(self, event: str) -> None:
        if event in STOP_EVENTS:
            state, reason = STOP_EVENTS[event]
            self._halt_now(state, Stopped(reason))
        if event == "door_open" and self.state in LOCKED_STATES:
            self.notes.append((self.minute, LOCKED))
        elif event == "door_open":
            self.door_is_open = self.door_was_opened = True
            self.notes.append((self.minute, OPENED))
        elif event == "door_close":
            self.door_is_open = False

    def _spend(self, minutes: int, state: str, detail: str, action: str, value: float | None = None) -> None:
        self._ready()
        self._count += 1
        if self._count > MAX_STEPS:
            self._halt_now("ERROR", Blocked(f"동작이 {MAX_STEPS}번을 넘음"))
        if self.minute + minutes > MAX_MINUTES:
            self._halt_now("ERROR", Blocked("전체 시간이 30시간을 넘음"))
        if state in LOCKED_STATES and self.door_is_open:
            self._halt_now("ERROR", Stopped(LEFT_OPEN))
        start, end = self.minute, self.minute + minutes
        self.state = state
        try:
            while self._events and self._events[0][0] < end:
                self.minute = self._events[0][0]
                self._handle(self._events.pop(0)[1])
            self.minute = end
        finally:
            if self.minute > start:
                self.steps.append(Step(start, self.minute, state, detail, action, value))
        self.state = "RESERVED"

    # 밖에서 보는 상태 -------------------------------------------------------

    def clock(self, minute: int | None = None) -> str:
        now = self.scene.hour * 60 + (self.minute if minute is None else minute)
        return f"{now // 60 % 24:02d}:{now % 60:02d}"

    def state_at(self, minute: int) -> str:
        if minute >= self.minute:
            return self.state
        return next(step.state for step in self.steps if step.start <= minute < step.end)

    def status(self, minute: int | None = None) -> dict:
        """시작 후 minute분의 상태를 LG ThinQ Connect와 같은 모양으로 돌려준다."""
        at = self.minute if minute is None else max(0, minute)
        state = self.state_at(at)
        left = 0 if state in {"END", "ERROR"} else max(0, self.planned - min(at, self.minute))
        return {
            "location": {"locationName": "MAIN"},
            "runState": {"currentState": state},
            "remoteControlEnable": {"remoteControlEnabled": True},
            "timer": {
                "remainHour": left // 60,
                "remainMinute": left % 60,
                "totalHour": self.planned // 60,
                "totalMinute": self.planned % 60,
            },
        }


class Controls:
    """기능 코드에 건네는 손잡이. 여기 없는 동작은 기능이 쓸 수 없다."""

    _limits = LIMITS

    def __init__(self, washer: Washer) -> None:
        self._washer = washer

    def _check(self, action: str, **values: object) -> None:
        self._washer._ready()
        try:
            for name, value in values.items():
                self._limits[action][name].check(value)
        except Blocked as error:
            self._washer._halt_now("ERROR", error)

    def _by_hand(self, button: str, value: float) -> float:
        """본체에서 맞춘 값이 있으면 그 값을 쓴다. 기능이 정한 값은 먼저 한계를 본 뒤라, 본체 값이 틀린 기능을 가려 주지 않는다."""
        washer = self._washer
        if button not in washer.hand or washer.hand[button] == value:
            return value
        action, name = HAND[button]
        self._check(action, **{name: washer.hand[button]})
        if value not in washer.own.setdefault(button, []):
            washer.own[button].append(value)
        return washer.hand[button]

    # 알아보기

    def hour(self) -> int:
        self._washer._ready()
        return (self._washer.scene.hour * 60 + self._washer.minute) // 60 % 24

    def weekday(self) -> str:
        self._washer._ready()
        days = (self._washer.scene.hour * 60 + self._washer.minute) // DAY
        return DAYS[(DAYS.index(self._washer.scene.weekday) + days) % 7]

    def load_kg(self) -> float:
        self._washer._ready()
        return self._washer.scene.load_kg

    def door_opened(self) -> bool:
        """시작한 뒤에 문이 한 번이라도 열렸는가."""
        self._washer._ready()
        return self._washer.door_was_opened

    # 움직이기

    def wash(self, minutes: int, temp: float) -> None:
        self._check("wash", minutes=minutes, temp=temp)
        temp = self._by_hand("temp", temp)
        self._washer._spend(int(minutes), "RUNNING", f"세탁 {temp}도", "wash", temp)

    def rinse(self, times: int) -> None:
        self._check("rinse", times=times)
        times = self._by_hand("rinse", times)
        self._washer._spend(RINSE_MINUTES * int(times), "RINSING", f"헹굼 {int(times)}번", "rinse")

    def spin(self, rpm: float, minutes: int) -> None:
        self._check("spin", rpm=rpm, minutes=minutes)
        rpm = self._by_hand("spin", rpm)
        self._washer._spend(int(minutes), "SPINNING", f"탈수 {rpm}", "spin", rpm)

    def tumble(self, minutes: int) -> None:
        self._check("tumble", minutes=minutes)
        self._washer._spend(int(minutes), "RUNNING", "살살 뒤집기", "tumble")

    # 기다리기와 알리기

    def wait_minutes(self, minutes: int) -> None:
        self._check("wait_minutes", minutes=minutes)
        self._washer._spend(int(minutes), "RESERVED", "기다림", "wait")

    def wait_until(self, hour: int) -> None:
        self._check("wait_until", hour=hour)
        now = self._washer.scene.hour * 60 + self._washer.minute
        self._washer._spend((int(hour) * 60 - now) % DAY, "RESERVED", f"{int(hour)}시까지 기다림", "wait")

    def notify(self, message: str) -> None:
        self._washer._ready()
        self._washer.notes.append((self._washer.minute, f"알림: {message}"))

    def set_sound(self, on: bool) -> None:
        self._washer._ready()
        self._washer.notes.append((self._washer.minute, "소리 켬" if on else "소리 끔"))


OPEN_ACTIONS = frozenset(name for name in vars(Controls) if not name.startswith("_"))
