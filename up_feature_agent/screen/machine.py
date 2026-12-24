"""화면에 보이는 세탁기 한 대. 3D 세탁기에서 누른 것을 가상 세탁기의 일로 바꾼다.

실제로 도는 것은 core의 가상 세탁기다. 시작을 누르면 끝까지 미리 돌려 한 일의 목록을 얻고, 3D 화면은 그것을 재생한다.
도중에 문을 열거나 멈추면 그 시각의 사건을 더해 처음부터 다시 돌린다. 같은 사건이면 늘 같은 일을 하므로
이미 지나간 부분은 그대로이고, 그 뒤만 달라진다. 사건은 누른 순서대로 쌓이고, 가상 세탁기도 그 순서대로 겪는다.

내 기능을 고른 채로 온도, 헹굼, 탈수 버튼을 누르면 이번 한 번은 본체에서 맞춘 값으로 돈다. 본체 조작이 기능보다 먼저다.
끝났거나 그만둔 일은 사용 기록(watch.events)으로 happened에 쌓아 두고, 집(screen.home)이 가져가 적는다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path

from core.setup import Refused, open_feature, read_setup, rollback
from core.washer import DAYS, HAND, LOCKED_STATES, OPENED, Controls, Scene, Washer
from screen.words import josa
from watch.events import Event, of_run

TEMPS = (20, 30, 40, 60, 95)
RINSES = (1, 2, 3, 4, 5)
SPINS = (400, 600, 800, 1000, 1200, 1400)
DAYS_OF_WEEK = tuple(DAYS)
STEPS = {"temp": TEMPS, "rinse": RINSES, "spin": SPINS}  # 버튼을 누를 때마다 넘어가는 값
WORKS = {"temp": ("세탁을", "온도를"), "rinse": ("헹굼을", "헹굼 횟수를"), "spin": ("탈수를", "탈수 세기를")}
BACK = {"temp": "온도는", "rinse": "헹굼 횟수는", "spin": "탈수 세기는"}
GAVE_UP = "그만둠"  # 끝까지 돌리지 않고 전원을 껐다

Feature = Callable[[Controls], None]


@dataclass(frozen=True)
class Course:
    id: str
    title: str
    mine: bool = False  # 고객의 말로 만든 기능
    # 아래는 기본 코스가 하는 일. 조작판에 보이는 값, 버튼으로 바꾸는 값, 실제로 도는 것이 모두 이것 하나를 본다
    wash: int = 0  # 세탁하는 분. 0이면 세탁을 하지 않아 온도를 쓰지 않는다
    rinses: bool = True  # 헹굼을 하는가
    top_spin: int = SPINS[-1]  # 이보다 빨리 탈수하지 않는다
    version: int = 0  # 내 기능의 버전


BUILT_IN = (
    Course("normal", "표준", wash=60),
    Course("delicate", "섬세", wash=30, top_spin=600),
    Course("rinse-spin", "헹굼+탈수"),
    Course("spin-only", "탈수", rinses=False),
)


class Pressed(Washer):
    """화면에서 누른 것을 누른 순서대로 겪는 가상 세탁기.

    Washer는 장면 시험에 맞춰 같은 분의 사건을 이름순으로 놓고, 도는 중에 온 문 열기는 무시한다. 화면에서 온 사건은 다르다.
    같은 분에 문을 열고 닫았으면 그 순서가 일어난 순서다. 그리고 잠긴 문은 Machine이 이미 거절했으니 여기까지 온 문 열기는
    정말 열린 것이다. 멈춰 둔 동안 연 문이 그렇다. 이어 한 뒤에 다시 돌려 보면 도는 일 한가운데에 놓이지만 문은 열렸었다.
    """

    def __init__(self, scene: Scene, hand: Mapping[str, float] | None = None) -> None:
        super().__init__(scene, hand)
        self._events = sorted(scene.events, key=lambda event: event[0])  # 분으로만 줄 세운다. 같은 분에서는 누른 순서가 남는다

    def _handle(self, event: str) -> None:
        if event == "door_open":
            self.door_is_open = self.door_was_opened = True
            self.notes.append((self.minute, OPENED))
        else:
            super()._handle(event)


@dataclass
class Run:
    id: int
    title: str
    feature: Feature
    scene: Scene
    washer: Washer
    version: int = 1
    begin: int = 0  # 화면이 이어서 보여 줄 시각
    playing: bool = True
    feature_id: str = ""  # 내 기능이면 꾸러미 이름. 기본 코스면 빈 글
    feature_version: int = 0
    day: date = date.min  # 시작한 날
    hand: dict = field(default_factory=dict)  # 이번에 본체에서 맞춘 값
    tried: tuple[int, ...] = ()  # 잠긴 문을 열려고 한 때
    noted: bool = False  # 사용 기록으로 남겼는가


@dataclass
class Machine:
    home: Path
    hour: int = 22
    weekday: str = "수"
    load_kg: float = 4
    power: bool = False
    course: str = "normal"
    temp: int = 40
    rinse: int = 2
    spin: int = 1200
    door_open: bool = False
    run: Run | None = None
    update: dict | None = None
    book: object | None = None  # 넣은 기능을 적는 기록부. 주지 않으면 폴더의 setup.json
    who: str = ""  # 이 화면을 쓰는 가족의 이름. 되돌릴 때 누가 했는지 적는다
    hand: dict = field(default_factory=dict)  # 내 기능을 고른 채로 본체에서 맞춘 값. 한 번 돌리면 지워진다
    happened: tuple[Event, ...] = ()  # 아직 적지 않은 사용 기록
    clock: Callable[[], datetime] = field(default=datetime.now, repr=False)  # 오늘이 며칠인지 알려 주는 시계
    ended: datetime | None = None  # 세탁기의 달력으로 앞의 일이 끝난 때. 하룻밤을 건너뛰면 달력도 넘어간다
    _runs: int = field(default=0, repr=False)

    # 코스 -------------------------------------------------------------------

    def courses(self) -> list[Course]:
        """기본 코스와 내 기능. 넣은 기능의 기록을 읽지 못해도 기본 코스는 돌릴 수 있어야 하므로 그때는 기본 코스만 준다."""
        return [*BUILT_IN, *self._mine()[0]]

    def _mine(self) -> tuple[list[Course], str]:
        """내 기능과, 기록을 읽지 못했으면 고객에게 할 말."""
        try:
            features = read_setup(self.home, book=self.book).features
            return [Course(f"my:{feature.id}", feature.title, True, version=feature.version) for feature in features], ""
        except Refused as error:
            return [], str(error)

    def chosen(self) -> Course:
        courses = self.courses()
        return next((course for course in courses if course.id == self.course), courses[0])

    def _feature(self) -> Feature:
        """고른 코스가 할 일. 고른 내 기능을 꺼낼 수 없으면 Refused."""
        temp, rinse, spin = self.temp, self.rinse, self.spin
        course = self.chosen()
        if course.mine:
            return open_feature(self.home, course.id.removeprefix("my:"), book=self.book)
        if self.course.startswith("my:") and (trouble := self._mine()[1]):
            raise Refused(trouble)  # 고른 내 기능이 사라진 것이 아니라 기록을 읽지 못한 것이다. 말없이 표준을 대신 돌리지 않는다

        def built_in(washer: Controls) -> None:
            if course.wash:
                washer.wash(course.wash, temp)
            if course.rinses:
                washer.rinse(rinse)
            washer.spin(min(spin, course.top_spin), 8)
            washer.notify(f"{course.title} 코스가 끝났어요")

        return built_in

    # 누르기 -----------------------------------------------------------------

    def press(self, name: str, minute: int | None = None) -> str:
        """누른 것을 처리하고 고객에게 할 말을 돌려준다. 할 말이 없으면 빈 글. minute는 도는 중일 때 화면이 보여 주던 시각."""
        if name in ("done", "updated"):
            if name == "done" and self.run:
                self.run.playing, self.run.begin = False, self.run.washer.minute
                if self.run.washer.state != "PAUSE":  # 멈춰 둔 일은 아직 끝나지 않았다
                    self._note()
            if name == "updated":
                self.update = None
            return ""
        if name == "door":
            return self._door(minute)
        if name == "power":
            return self._power(minute)
        if name not in ("start", "dial", "temp", "rinse", "spin", "mine"):
            return ""
        if not self.power:
            return "전원 버튼을 먼저 눌러 주세요."
        if name == "start":
            return self._start(minute)
        if self.busy():
            return self.cannot("바꿀")
        if name in ("dial", "mine"):
            return self._turn(mine=name == "mine")
        return self._step(name)

    def busy(self) -> bool:
        """돌고 있거나 멈춰 둔 채로 끝나지 않았다."""
        return self.run is not None and (self.run.playing or self.run.washer.state == "PAUSE")

    def cannot(self, what: str) -> str:
        """하던 일이 있어 지금은 못 한다고 하는 말. what은 '바꿀', '되돌릴'처럼 '수 없어요' 앞에 올 말. busy()일 때만 부른다.

        멈춤을 누르라고는 하지 않는다. 멈춰도 바꿀 수 없기는 마찬가지이고, 멈춰 둔 동안에는 그 버튼이 다시 돌리는 버튼이다.
        """
        if self.run.playing:
            return f"도는 중에는 {what} 수 없어요. 끝날 때까지 기다리거나, 그만두려면 전원을 꺼 주세요."
        return f"멈춰 둔 일이 있어 {what} 수 없어요. 시작을 눌러 끝까지 돌리거나, 그만두려면 전원을 꺼 주세요."

    def choose(self, course_id: str) -> None:
        if course_id != self.course:
            self.hand = {}  # 본체에서 맞춘 값은 그 기능을 고른 동안만 남는다
        self.course = course_id
        self._clear()

    def _clear(self) -> None:
        self.run = None

    def _turn(self, mine: bool) -> str:
        own, trouble = self._mine()
        courses = own if mine else [*BUILT_IN, *own]
        if not courses:
            return trouble or "아직 만든 기능이 없어요. 채팅이나 마이크로 원하는 기능을 말해 주세요."
        now = self.chosen().id  # 고른 기능이 사라졌으면 조작판에는 표준이 보인다. 보이는 것의 다음으로 간다
        spot = next((i for i, course in enumerate(courses) if course.id == now), -1)
        self.choose(courses[(spot + 1) % len(courses)].id)
        return ""

    def _step(self, name: str) -> str:
        """온도, 헹굼, 탈수 버튼. 누르면 조작판의 값이 달라지거나, 달라지지 않는 까닭을 듣는다."""
        course = self.chosen()
        if course.mine:
            now = self.hand.get(name)
            new = STEPS[name][0] if now is None else next((step for step in STEPS[name] if step > now), None)
            return self.by_hand(name, new) or self.said_by_hand(name)
        if name == "temp" and not course.wash:
            return f"'{course.title}' 코스는 세탁을 하지 않아 온도를 맞출 수 없어요. 맞추려면 다른 코스를 골라 주세요."
        if name == "rinse" and not course.rinses:
            return f"'{course.title}' 코스는 헹굼을 하지 않아 헹굼 횟수를 맞출 수 없어요. 맞추려면 다른 코스를 골라 주세요."
        steps = {"temp": TEMPS, "rinse": RINSES, "spin": [spin for spin in SPINS if spin <= course.top_spin]}[name]
        now = min(self.spin, course.top_spin) if name == "spin" else getattr(self, name)  # 탈수는 조작판에 보이는 값에서 올린다
        setattr(self, name, next((step for step in steps if step > now), steps[0]))
        self._clear()
        return ""

    def by_hand(self, name: str, value: int | None) -> str:
        """내 기능을 고른 채로 본체에서 값을 맞춘다. 이번 한 번은 기능이 정한 값 대신 이 값으로 돈다. None이면 기능이 정한 값으로 돌아간다.

        맞췄으면 빈 글, 못 맞췄으면 그 까닭을 돌려준다. 그 기능이 지금 그 일을 하지 않으면 맞추지 않는다. 맞췄다고 하면 거짓말이 된다.
        """
        course = self.chosen()
        if self.busy():
            return self.cannot("바꿀")
        if value is not None:
            try:
                feature = self._feature()
            except Refused as error:
                return str(error)
            tried = Washer(Scene(hour=self.hour, weekday=self.weekday, load_kg=self.load_kg)).run(feature)
            if not any(step.action == HAND[name][0] for step in tried.steps):
                work, what = WORKS[name]
                title = f"'{course.title}'"
                return f"{josa(title, '은/는')} 지금은 {work} 하지 않아 {what} 맞출 수 없어요."
        self.hand = {button: kept for button, kept in {**self.hand, name: value}.items() if kept is not None}
        self._clear()
        return ""

    def said_by_hand(self, name: str) -> str:
        """본체에서 값을 맞춘 뒤 고객에게 하는 말."""
        value = self.hand.get(name)
        if value is None:
            return f"{BACK[name]} 다시 만들 때 정한 값으로 돌려요."
        how = {"temp": f"{value}도로 빨아요", "rinse": f"헹굼을 {value}번 해요", "spin": f"탈수를 {josa(str(value), '으로/로')} 돌려요"}[name]
        return f"이번 한 번은 {how}. 기능이 정한 값보다 본체에서 맞춘 값이 먼저예요."

    def _power(self, minute: int | None = None) -> str:
        gave_up = self.busy()  # 돌고 있었든 멈춰 뒀든 하던 일은 여기서 끝난다
        if gave_up:
            self._note(self._at(minute) if self.run.playing else self.run.washer.minute)
        self.power = not self.power
        self.hand = {}
        self._clear()
        return "전원을 꺼서 하던 일을 그만뒀어요." if gave_up else ""

    def now(self) -> datetime:
        """세탁기의 달력으로 지금. 가상 세탁기는 하룻밤을 바로 건너뛰므로, 돌릴수록 진짜 시계보다 앞서간다."""
        return max(self.clock(), self.ended or datetime.min)

    def _day(self) -> date:
        """새로 시작하는 일의 날짜. 조작판의 시각이 앞의 일이 끝난 때보다 이르면 다음 날로 넘긴다."""
        start = datetime.combine(self.clock().date(), time(self.hour))
        while self.ended and start < self.ended:
            start += timedelta(days=1)
        return start.date()

    def _note(self, gave_up: int | None = None) -> None:
        """끝났거나 그만둔 일을 사용 기록으로 쌓아 둔다. 일 하나에 한 번만. gave_up은 그만둔 때(시작 후 몇 분)."""
        run = self.run
        if run is None or run.noted:
            return
        run.noted = True
        took = run.washer.minute if gave_up is None else gave_up
        self.ended = datetime.combine(run.day, time(run.scene.hour)) + timedelta(minutes=took)
        events = of_run(run.washer, run.day, run.feature_id, run.feature_version, run.title, run.tried)
        if gave_up is not None:
            ran = replace(events[0], detail={**events[0].detail, "state": GAVE_UP, "minutes": gave_up})
            events = [ran, *(event for event in events[1:] if event.detail.get("minute", 0) <= gave_up)]
        self.happened = (*self.happened, *events)
        self.hand = {}  # 본체에서 맞춘 값은 한 번 돌리면 지워진다. 다음에도 바꾸려면 다시 맞춰야 한다

    def _start(self, minute: int | None) -> str:
        if self.run and self.run.playing:
            self._happen(self._at(minute), "stop_button", playing=False)
            return ""
        if self.door_open:
            return "문이 열려 있어요. 문을 닫고 시작을 눌러 주세요."
        if self.run and self.run.washer.state == "PAUSE":  # 멈춘 사건을 지우면 멈춘 자리부터 그대로 이어진다
            at = self.run.washer.minute
            self._replay(tuple(event for event in self.run.scene.events if event != (at, "stop_button")), at, playing=True)
            return ""
        try:
            feature = self._feature()
        except Refused as error:
            return str(error)
        course = self.chosen()
        hand = dict(self.hand) if course.mine else {}
        self._runs += 1
        scene = Scene(hour=self.hour, weekday=self.weekday, load_kg=self.load_kg)
        self.run = Run(
            self._runs,
            course.title,
            feature,
            scene,
            Pressed(scene, hand).run(feature),
            feature_id=course.id.removeprefix("my:") if course.mine else "",
            feature_version=course.version,
            day=self._day(),
            hand=hand,
        )
        return ""

    def _door(self, minute: int | None) -> str:
        """문은 손으로 여닫는다. 하던 일이 있으면 가상 세탁기와 기능도 알도록 그 시각의 사건으로 남긴다. 멈춰 둔 동안에도 그렇다."""
        if not self.busy():
            self.door_open = not self.door_open
            return ""
        at = self._at(minute)
        if not self.door_open and self.run.washer.state_at(at) in LOCKED_STATES:
            self.run.tried = (*self.run.tried, at)  # 열어 주지는 않지만, 열려고 한 것은 사용 기록에 남긴다
            return "도는 중이라 문이 잠겨 있어요. 멈춤을 누르면 열 수 있어요."
        self.door_open = not self.door_open
        self._happen(at, "door_open" if self.door_open else "door_close", playing=self.run.playing)
        return ""

    def _at(self, minute: object) -> int:
        """화면이 알려 준 시각을 하던 일 안의 시각으로 고른다.

        화면은 begin부터 끝까지만 보여 준다. 그 밖의 값은 가까운 쪽 끝으로 보고, 시각이 없거나 숫자가 아니면 화면이 마지막으로 알던 begin으로 본다.
        그래서 사건은 늘 누른 순서대로 뒤에만 쌓인다. 멈춰 둔 동안에는 begin이 곧 끝이라 무엇이 와도 멈춘 시각이다.
        """
        run = self.run
        try:
            minute = int(minute)
        except (TypeError, ValueError, OverflowError):
            return run.begin
        return max(run.begin, min(minute, run.washer.minute))

    def _happen(self, minute: int, event: str, playing: bool) -> None:
        self._replay((*self.run.scene.events, (minute, event)), minute, playing)

    def _replay(self, events: tuple[tuple[int, str], ...], minute: int, playing: bool) -> None:
        run = self.run
        run.scene = Scene(hour=run.scene.hour, weekday=run.scene.weekday, load_kg=run.scene.load_kg, events=events)
        run.washer = Pressed(run.scene, run.hand).run(run.feature)
        run.version, run.begin, run.playing = run.version + 1, minute, playing

    # 업데이트 ----------------------------------------------------------------

    def updated(self, title: str, course_id: str | None, back: bool = False) -> None:
        """기능을 넣거나 되돌린 뒤 부른다. 3D 세탁기의 표시창에 업데이트가 보인다.

        넣거나 되돌리기는 이미 끝난 일이다. 그 뒤에 기록을 읽지 못해도 여기서 죽지 않고 표시창에 알린다.
        """
        self.power = True
        there = course_id in [course.id for course in self.courses()]
        try:
            number = read_setup(self.home, book=self.book).number
        except Refused:
            # 화면은 번호가 달라졌는지만 보므로, 보여 주던 업데이트의 다음 번호면 된다.
            # 읽지 못하는 동안에는 내 기능이 있는지 알 수 없으니 말한 대로 골라 둔다. 표준으로 바꿔 두면 방금 넣은 기능 대신 표준이 돈다
            number, there = (self.update or {"id": 0})["id"] + 1, there or str(course_id).startswith("my:")
        self.choose(course_id if there else "normal")
        self.update = {
            "id": number,
            "title": "전으로 되돌리는 중" if back else "업데이트 중",
            "after": "되돌렸어요" if back else "새 기능이 들어왔어요",
            "course": title,
        }

    def undo(self, seen: int | None = None) -> str:
        """마지막으로 넣은 것을 되돌린다. seen은 고객이 되돌리기를 고를 때 화면이 보여 주던 세탁기의 모습(설정 번호).

        그 사이 기능이 바뀌었으면 고객이 본 것과 다른 것이 빠지므로 되돌리지 않고 그렇다고 말한다. seen을 주지 않으면 지금 모습에서 되돌린다.
        """
        if self.busy():
            return self.cannot("되돌릴")
        try:
            now = read_setup(self.home, book=self.book).number if seen is None else seen
            after = rollback(self.home, now, book=self.book, by=self.who)
        except Refused as error:
            return str(error)
        self.updated(after.why.split(": ", 2)[-1], None, back=True)  # 까닭은 '되돌림: 설치: 제목' 꼴이다. 이번에 되돌린 것의 제목만 보여 준다
        names = ", ".join(f"'{feature.title}'" for feature in after.features)
        return f"되돌렸어요. 지금 들어 있는 내 기능: {names}." if names else "되돌렸어요. 이제 들어 있는 내 기능이 없어요."

    # 3D 화면에 보내는 것 --------------------------------------------------------

    def snapshot(self) -> dict:
        course = self.chosen()
        run = self.run
        return {
            "hour": self.hour,
            "load_kg": self.load_kg,
            "door_open": self.door_open,
            "update": self.update,
            "panel": {
                "power": self.power,
                "course": course.id,
                "courses": [{"id": one.id, "title": one.title, "mine": one.mine} for one in self.courses()],
                "values": self._values(course),
            },
            "run": run and {
                "id": run.id,
                "version": run.version,
                "from": run.begin,
                "playing": run.playing,
                "hour": run.scene.hour,
                "total": run.washer.minute,
                "state": run.washer.state,
                "steps": [
                    {"start": step.start, "end": step.end, "state": step.state, "detail": step.detail, "action": step.action, "value": step.value}
                    for step in run.washer.steps
                    if step.end > step.start
                ],
                "notes": [[minute, text] for minute, text in run.washer.notes],
            },
        }  # fmt: skip

    def _values(self, course: Course) -> str:
        if course.mine:
            hand = self.hand
            parts = [f"{hand['temp']}℃"] if "temp" in hand else []
            parts += [f"헹굼 {hand['rinse']}번"] if "rinse" in hand else []
            parts += [f"탈수 {hand['spin']}"] if "spin" in hand else []
            return "  ".join(["손으로 맞춤", *parts]) if parts else "내 말로 만든 기능"
        parts = [f"{self.temp}℃"] if course.wash else []
        parts += [f"헹굼 {self.rinse}번"] if course.rinses else []
        return "  ".join([*parts, f"탈수 {min(self.spin, course.top_spin)}"])
