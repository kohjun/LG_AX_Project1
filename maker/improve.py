"""쓰던 기능 고치기. 신호를 요청으로 바꿔 새 기능과 같은 길(설계서 → 코드 → 검사 → 시험)로 보낸다(계획서 5절).

새 기능을 만들 때와 다른 점은 셋이다.
    되묻지 않는다          고객이 시킨 일이 아니다. 모르겠으면 만들지 않는다
    쓰던 기능을 함께 준다   코드와 통과한 장면에서 출발해 고칠 곳만 고치게 한다
    예전 것과 견준다       장면을 통과한 코드를 옛 버전과 나란히 돌린다(watch.replay). 고칠 것 말고 다른 것이 달라지면 내놓지 않는다
되돌림 신호만은 고객에게 한 번 묻는다. 왜 뺐는지 듣고, 그 대답을 고객의 말로 삼아 다시 만든다.

잠긴 것은 여러 번 바꿨다고 고쳐 주지 않는다. 한계 밖의 값은 요청으로 바꾸지 않고(Unfixable), AI가 쓴 코드는 검사기와 가상 세탁기의 한계를 그대로 거친다.
잠긴 문을 열려고 한 것도 '일찍 꺼내러 왔다'로만 읽는다. 문 잠금을 푸는 길은 없다.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from core.limits import Blocked
from core.washer import HAND, LIMITS
from maker.make import Made, Talk, plan, write
from maker.model import Model
from watch.events import Event
from watch.replay import Verdict, cases, judge
from watch.signals import LATE, UNDONE, Signal, find
from watch.suggest import FAILED, WAITING, Suggestion, pick, proof, raised, words

SAW = "[쓰는 모습을 보고 고침]"  # 고친 버전의 꾸러미에 고객의 말과 함께 적어 두는 말
WHY = "[되돌린 까닭]"
PARTS = {"temp": ("세탁", "물 온도"), "rinse": ("헹굼", "횟수"), "spin": ("탈수", "회전수")}

RULES = """이번 일은 새 기능을 만드는 것이 아니다. 고객이 쓰던 기능(<고칠 기능>)을 <고칠 것>대로 고쳐 다음 버전을 낸다.
- 되묻지 않는다. 바꿀 수 없는 것을 바꿔야만 되는 일이면 못 만듦으로 한다.
- id와 title은 고칠 기능의 것을 그대로 쓴다.
- <고칠 것>에 없는 것은 고칠 기능과 똑같이 둔다. 코드와 장면 모두 고칠 기능의 것에서 출발해 달라지는 곳만 바꾼다.
- 장면에는 고객이 실제로 돌리는 때(<지켜본 것>의 시작 시각)에 시작하는 것이 들어 있어야 한다.
- 고친 코드는 장면을 통과한 뒤에, 고칠 기능과 같은 형편에서 나란히 돌려 견준다. 고칠 것 말고 다른 것이 달라졌으면 내놓지 않는다."""


class Unfixable(ValueError):
    """이 신호로는 고쳐 달라고 할 수 없다."""


@dataclass(frozen=True)
class Old:
    """고칠 기능. 세탁기에 들어 있는(되돌림이면 방금 뺀) 버전이다."""

    id: str
    version: int
    title: str
    made_from: str  # 이 버전을 만들 때의 고객의 말
    code: str
    scenes: tuple[dict, ...]  # 이 버전이 통과한 장면


@dataclass
class Fix(Talk):
    """고쳐 달라는 요청. 고객의 말 뒤에, 고칠 기능과 지켜본 것을 우리가 적어 덧붙인다."""

    more: str = ""

    def __str__(self) -> str:
        return f"{Talk.__str__(self)}\n\n{self.more}"


@dataclass(frozen=True)
class Improved:
    made: Made
    verdict: Verdict  # 예전 것과 견준 결과. 만들지 못했으면 비어 있다
    made_from: str  # 고친 버전의 꾸러미에 적을 말

    @property
    def ok(self) -> bool:
        return self.made.status == "시험 통과"


def improve(
    model: Model,
    signal: Signal,
    old: Old,
    events: Sequence[Event],
    now: datetime,
    answer: str = "",
    tell: Callable[[str], None] = lambda status: None,
) -> Improved:
    """신호 하나로 고친 버전을 만든다. events는 세탁기를 쓴 기록, now는 세탁기의 달력으로 지금이다.

    되돌림 신호에는 왜 뺐는지 고객이 한 대답(answer)이 있어야 한다. 고쳐 달라고 할 수 없는 신호면 Unfixable.
    만든 것을 세탁기에 넣을지는 고객이 정한다. 여기서는 넣지 않는다.
    """
    talk = fix(signal, old, events, now, answer)
    design = plan(model, talk, asks=False)
    if design.lane != "만들기":
        why = design.why if design.lane == "못 만듦" else "되물을 수 없는 일에 되물었습니다."
        tell("못 만듦")
        return Improved(Made("못 만듦", design.model_copy(update={"lane": "못 만듦", "why": why}), why=why), Verdict(), "")
    design = design.model_copy(update={"id": old.id, "title": old.title})  # 이름이 달라지면 다른 기능이 되어 옛 버전과 나란히 남는다
    tell("설계됨")

    def also(code: str) -> list[str]:
        return [f"예전 것과 견줌. {problem}" for problem in judge(signal, old.code, code, old.scenes, events, now).problems]

    made = write(model, talk, design, tell, also)
    verdict = judge(signal, old.code, made.code, old.scenes, events, now) if made.status == "시험 통과" else Verdict()
    return Improved(made, verdict, _made_from(signal, old, answer))


@dataclass(frozen=True)
class Proposal:
    """오늘 고객에게 꺼낼 것 하나."""

    signal: Signal
    old: Old
    improved: Improved | None = None  # 만들어 본 고친 버전. 되돌림이면 아직 없다. 고객의 대답을 들은 뒤에 만든다
    why: str = ""  # 꺼내지 못하는 까닭. 꺼낼 수 있으면 빈 글

    @property
    def ready(self) -> bool:
        """고객에게 보여 줄 수 있는가. 되돌림은 물음만으로 꺼낸다."""
        return not self.why and (self.signal.kind == UNDONE or (self.improved is not None and self.improved.ok))

    @property
    def words(self) -> str:
        """고객에게 할 말. 무엇을 보았고 어떻게 고칠지, 그리고 지난 나날로 다시 돌려 본 결과."""
        said = words(self.signal, self.old.title)
        if self.improved is None:
            return said
        verdict = self.improved.verdict
        return f"{said} {proof(verdict.runs, verdict.before, verdict.after)}".strip()

    def suggestion(self, now: datetime, new: int | None = None) -> Suggestion:
        """장부에 적을 제안. 꺼내지 못하면 닫힌 것(못 만듦)으로 적어, 날마다 같은 일로 AI를 부르지 않게 한다."""
        if self.ready:
            return raised(self.signal, now, self.words, new, WAITING)
        return raised(self.signal, now, state=FAILED)


def propose(
    model: Model,
    events: Sequence[Event],
    now: datetime,
    known: Callable[[str, int], Old | None],
    past: Sequence[Suggestion],
    tell: Callable[[str], None] = lambda status: None,
) -> Proposal | None:
    """하루에 한 번 하는 일. 기록에서 신호를 찾아 꺼낼 것 하나를 고르고, 고친 버전까지 만들어 본다. 꺼낼 것이 없으면 None.

    known은 기능의 이름과 버전으로 고칠 기능을 찾아 준다(없으면 None). past는 지금까지 꺼낸 제안의 장부다.
    세탁기에 넣지도 장부에 적지도 않는다. 꾸러미로 저장하고 고객에게 보이고 장부에 적는 것은 부른 쪽이 한다.
    """
    signal = pick(find(events, now), past, now)
    old = known(signal.feature, signal.version) if signal else None
    if signal is None or old is None:
        return None
    if signal.kind == UNDONE:
        return Proposal(signal, old)
    try:
        improved = improve(model, signal, old, events, now, tell=tell)
    except Unfixable as error:
        return Proposal(signal, old, why=str(error))
    return Proposal(signal, old, improved, "" if improved.ok else improved.made.why)


def question(signal: Signal, old: Old) -> str:
    """되돌림 신호일 때 고객에게 하는 물음."""
    return words(signal, old.title)


def fix(signal: Signal, old: Old, events: Sequence[Event] = (), now: datetime = datetime.max, answer: str = "") -> Fix:
    """신호를 고쳐 달라는 요청으로 바꾼다."""
    if (signal.feature, signal.version) != (old.id, old.version):
        raise Unfixable("신호가 난 기능과 고칠 기능이 다름")
    hours = sorted({case.scene.hour for case in cases((), events, old.id, old.version, now)})
    usual = f" 최근에는 {', '.join(f'{hour}시' for hour in hours)}에 시작했다." if hours else ""
    if signal.kind == UNDONE:
        if not answer.strip():
            raise Unfixable("왜 뺐는지 듣지 못함")
        saw = f"고객은 이 기능을 넣고 {signal.ask['days']}일 만에 뺐다. 왜 뺐는지 물었고, 대답은 위의 <고객> 안에 있다."
        todo = "고객의 대답에 맞게 고친다. 대답에 없는 것은 고칠 기능과 똑같이 둔다."
        return Fix(old.made_from, [(question(signal, old), answer)], _more(old, saw, todo))
    saw, todo = (_late if signal.kind == LATE else _by_hand)(signal)
    return Fix(old.made_from, [], _more(old, saw + usual, todo))


def _late(signal: Signal) -> tuple[str, str]:
    ask = signal.ask
    saw = (
        f"고객은 {ask['since']}부터 이 기능을 {ask['of']}번 돌렸고, 그 가운데 {ask['times']}번은 빨래가 다 되기 전에 꺼내러 와서 문을 열었다. "
        f"최근 세 번은 {', '.join(ask['opened'])}에 열었다."
    )
    todo = (
        f"고객이 돌리는 때에 시작하면, 빨래를 다루는 일(세탁, 헹굼, 탈수, 뒤집기)이 모두 {ask['by']}까지 끝나 있게 한다. 지금은 {ask['ends']}에 끝난다.\n"
        "하는 일의 종류와 순서, 값(온도, 횟수, 회전수, 걸리는 분)은 어느 때에 시작하든 지금과 똑같이 두고, 기다리는 것만 바꾼다.\n"
        "어느 때에 시작하든 지금보다 늦게 끝나면 안 된다. wait_until은 다음에 오는 그 시각까지 기다리므로, 그 시각을 막 지난 때에 부르면 하루 가까이 기다린다.\n"
        "문 잠금은 바꿀 수 없다. 문을 일찍 열 수 있게 하는 것이 아니라, 고객이 오기 전에 일이 끝나 있게 하는 것이다."
    )
    return saw, todo


def _by_hand(signal: Signal) -> tuple[str, str]:
    ask = signal.ask
    what, to = ask.get("what"), ask.get("to")
    if what not in HAND:
        raise Unfixable(f"본체에서 맞출 수 없는 값: {what}")
    action, name = HAND[what]
    try:
        LIMITS[action][name].check(to)
    except Blocked as error:  # 여러 번 맞췄다고 한계를 고쳐 주지 않는다
        raise Unfixable(f"한계 밖의 값은 기능에 넣지 않음: {error}") from error
    work, value = PARTS[what]
    saw = (
        f"고객은 {ask['since']}부터 이 기능을 {ask['of']}번 돌렸고, 그 가운데 {ask['times']}번은 시작하기 전에 본체에서 {work} {value}를 바꿔 맞췄다. "
        f"맞춘 값은 차례로 {', '.join(f'{one:g}' for one in ask.get('set', []))}이다."
    )
    todo = (
        f"고객이 본체에서 맞추지 않아도, 이 기능이 하는 모든 {work}에서 {value}를 {to:g}(으)로 한다. 지금 기능이 정한 값은 {', '.join(f'{one:g}' for one in ask.get('was', []))}이다.\n"
        f"고칠 기능을 본체에서 {work} {value} {to:g}(으)로 맞추고 돌린 것과 똑같이 돌아야 한다. 그 밖의 값과 순서, 기다림, 알림은 그대로 둔다."
    )
    return saw, todo


def _more(old: Old, saw: str, todo: str) -> str:
    scenes = "\n".join(json.dumps(scene, ensure_ascii=False) for scene in old.scenes)
    kept = f"이름: {old.id} (버전 {old.version})\n제목: {old.title}\n코드:\n{old.code.rstrip()}\n통과한 장면:\n{scenes}"
    return f"<고칠 기능>\n{kept}\n</고칠 기능>\n\n<지켜본 것>\n{saw}\n</지켜본 것>\n\n<고칠 것>\n{todo}\n</고칠 것>\n\n{RULES}"


def _made_from(signal: Signal, old: Old, answer: str) -> str:
    """고친 버전의 꾸러미에 적을 말. 고객이 처음 한 말에, 왜 고쳤는지를 한 줄 덧붙인다. 여러 번 고치면 한 줄씩 쌓인다."""
    if signal.kind == UNDONE:
        note = f"{WHY} {answer.strip()}"
    elif signal.kind == LATE:
        note = f"{SAW} {signal.ask['by']}까지 끝나게"
    else:
        work, value = PARTS[signal.ask["what"]]
        note = f"{SAW} {work} {value} {signal.ask['to']:g}"
    return f"{old.made_from}\n{note}"
