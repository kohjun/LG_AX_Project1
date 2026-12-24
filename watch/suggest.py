"""제안. 신호 가운데 무엇을 고객에게 꺼낼지 고르고, 왜 꺼내는지를 날짜와 횟수로 말한다(계획서 5절).

    한 번에 하나    고객이 답하지 않은 제안이 있으면 다른 것을 꺼내지 않는다
    거절하면 30일   거절한 제안과, 넣었다가 되돌린 고친 버전의 제안은 30일 동안 다시 꺼내지 않는다
    못 만들면 7일   고친 버전을 만들지 못한 신호는 7일 뒤에 다시 해 본다. 날마다 같은 일로 AI를 부르지 않는다

제안을 받을지는 고객이 정한다. 여기서는 꺼낼지 말지만 정하고, 세탁기는 건드리지 않는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from watch.signals import BY_HAND, LATE, UNDONE, Signal

WAITING, TAKEN, DECLINED, FAILED, BACK = "기다림", "켬", "거절", "못 만듦", "되돌림"
STATES = (WAITING, TAKEN, DECLINED, FAILED, BACK)
QUIET = {DECLINED: timedelta(days=30), BACK: timedelta(days=30), FAILED: timedelta(days=7)}  # 닫힌 뒤 이만큼은 같은 것을 꺼내지 않는다
NAMES = {"temp": "세탁 물 온도", "rinse": "헹굼 횟수", "spin": "탈수 세기"}
UNITS = {"temp": "도", "rinse": "번", "spin": ""}


@dataclass(frozen=True)
class Suggestion:
    """고객에게 꺼낸 제안 하나. 같은 신호를 다시 꺼내지 않으려고 닫힌 것도 남겨 둔다."""

    key: str  # 신호의 이름(Signal.key). 같은 기능의 같은 버전에서 같은 일이면 같다
    kind: str
    feature: str
    version: int  # 고치려는 버전
    raised: datetime  # 꺼낸 때. 세탁기의 달력
    state: str = WAITING
    closed: datetime | None = None  # 고객이 답했거나 만들지 못한 때
    new: int | None = None  # 만들어 둔 고친 버전
    words: str = ""  # 고객에게 한 말
    ask: dict = field(default_factory=dict)
    seen: tuple[datetime, ...] = ()
    id: int | None = None  # 장부에 적힌 번호
    request: str | None = None  # 고친 버전을 만든 요청이 기록에서 받은 번호

    def __post_init__(self) -> None:
        if self.state not in STATES:
            raise ValueError(f"모르는 상태: {self.state}")


def raised(signal: Signal, now: datetime, words: str = "", new: int | None = None, state: str = WAITING) -> Suggestion:
    """신호를 제안으로 적는다. 만들지 못했으면 state에 FAILED를 주어 닫힌 것으로 적는다."""
    closed = None if state == WAITING else now
    return Suggestion(signal.key, signal.kind, signal.feature, signal.version, now, state, closed, new, words, dict(signal.ask), signal.seen)


def pick(signals: Sequence[Signal], past: Sequence[Suggestion], now: datetime) -> Signal | None:
    """지금 꺼낼 신호 하나. 꺼낼 것이 없으면 None.

    되돌림을 먼저 본다. 기능을 뺀 까닭은 시간이 지나면 고객도 잊는다. 그다음은 근거가 많은 것부터다.
    """
    if any(one.state == WAITING for one in past):
        return None
    open_ = [signal for signal in signals if not _quiet(signal.key, past, now)]
    return min(open_, key=lambda signal: (signal.kind != UNDONE, -len(signal.seen), signal.key), default=None)


def _quiet(key: str, past: Sequence[Suggestion], now: datetime) -> bool:
    """이 신호를 아직 다시 꺼내면 안 되는가."""
    for one in past:
        if one.key != key or one.closed is None:
            continue
        if one.state == TAKEN or now - one.closed < QUIET.get(one.state, timedelta(0)):
            return True  # 받아들인 제안은 다시 꺼낼 일이 없다. 고친 버전이 켜지면 신호의 이름부터 달라진다
    return False


def words(signal: Signal, title: str) -> str:
    """고객에게 할 말. 무엇을 보았는지 날짜와 횟수로 먼저 말하고, 어떻게 고칠지 묻는다."""
    ask = signal.ask
    if signal.kind == UNDONE:
        soon = "넣은 날 바로" if ask["days"] == 0 else f"넣고 {_days(ask['days'])} 만에"
        return f"'{title}' 기능을 {soon} 빼셨네요. 어떤 점이 불편하셨는지 알려 주시면 고쳐서 다시 만들어 볼게요."
    if signal.kind not in (LATE, BY_HAND):
        raise ValueError(f"모르는 신호: {signal.kind}")
    often = f"{ask['of']}번 모두" if ask["times"] == ask["of"] else f"그 가운데 {ask['times']}번은"
    since = f"{_date(ask['since'])}부터 '{title}' 기능을 {ask['of']}번 돌리셨는데, {often}"
    if signal.kind == LATE:
        opened = _clocks(ask["opened"])
        return f"{since} 빨래가 다 되기 전에 문을 여셨어요(최근에는 {opened}). 지금은 {_clock(ask['ends'])}에 끝나요. {_clock(ask['by'])}까지 끝나게 고칠까요? 빨래하는 방법은 그대로예요."
    name, value = NAMES[ask["what"]], f"{ask['to']:g}{UNITS[ask['what']]}"
    return f"{since} 본체에서 {name}를 바꿔 맞추셨어요(가장 자주 맞춘 값 {value}). 버튼을 누르지 않아도 처음부터 {value}{_ro(value)} 돌게 고칠까요?"


def change(kind: str, ask: dict) -> list[list[str]]:
    """고치면 달라지는 것을 [무엇, 지금, 고친 뒤]로. 되돌림은 고객의 대답에 달려 있어 비어 있다."""
    if kind == LATE:
        return [["끝나는 시각", _clock(ask["ends"]), f"{_clock(ask['by'])}까지"]]
    if kind == BY_HAND:
        unit = UNITS[ask["what"]]
        return [[NAMES[ask["what"]], ", ".join(f"{value:g}{unit}" for value in ask["was"]), f"{ask['to']:g}{unit}"]]
    return []


def proof(runs: int, before: int, after: int) -> str:
    """고친 버전을 지난 나날로 다시 돌려 본 결과를 고객에게 하는 말. 견준 것이 없으면 빈 글."""
    if not runs:
        return ""
    return f"최근 14일에 돌린 {runs}번을 고친 기능으로 다시 돌려 보니, {before}번 있던 일이 {'없어져요' if after == 0 else f'{after}번으로 줄어요'}."


def _date(iso: str) -> str:
    year, month, day = iso.split("-")
    return f"{int(month)}월 {int(day)}일"


def _days(days: int) -> str:
    return {1: "하루", 2: "이틀", 3: "사흘", 4: "나흘", 5: "닷새", 6: "엿새", 7: "이레"}.get(days, f"{days}일")


def _clock(clock: str) -> str:
    """06:30 → 아침 6시 30분. 고객이 읽는 말이다."""
    hour, minute = (int(part) for part in clock.split(":"))
    part = "밤" if hour < 5 or hour >= 21 else "아침" if hour < 12 else "오후" if hour < 18 else "저녁"
    return f"{part} {hour % 12 or 12}시" + (f" {minute}분" if minute else "")


def _clocks(clocks: Sequence[str]) -> str:
    return ", ".join(dict.fromkeys(_clock(clock) for clock in clocks))


def _ro(value: str) -> str:
    """'로'와 '으로' 가운데 맞는 것. 숫자로 끝나는 말은 그 숫자를 읽은 소리로 가린다."""
    if value.endswith(("도", "번")):
        return "로" if value.endswith("도") else "으로"  # 30도로, 3번으로
    return "로" if value[-1] in "1245789" else "으로"  # 800(팔백)으로. 0·3·6으로 끝나면 받침이 있고, 1·7·8은 ㄹ 받침이라 '로'
