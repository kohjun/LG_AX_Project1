"""고객이 말하지 않은 것 찾기. AI가 아니라 평범한 코드가 설계서를 훑는다.

AI는 자기가 정한 값을 모르고 지나칠 수 있다. 그래서 설계서의 장면에서 세 가지를 직접 찾는다.
- 끝난 뒤: 젖은 빨래가 통에 오래 남는가, 물이 많이 남은 채로 끝나는가
- 숨은 값: 장면에는 있는데 고객이 말한 적 없는 온도, 시간, 횟수, 세기, 시각
- 정한 값: AI가 스스로 정했다고 적은 것

여기서는 사실만 찾는다. 고객이 알고 시킨 일인지는 make.py에서 AI가 가린다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from core.scenes import FIELDS, read_scene
from core.washer import DAY, RINSE_MINUTES
from maker.shapes import About, Assumed

LONG_WAIT = 120  # 가정: 젖은 빨래가 이만큼(분) 이상 남으면 살핀다
WEAK_SPIN = 800  # 가정: 이보다 약하게만 탈수하면 물이 많이 남는다고 본다

NAMES = {"wash": "세탁", "rinse": "헹굼", "spin": "탈수", "tumble": "뒤집기"}
VALUES = {"temp": "온도 {:g}도", "rpm": "세기 {:g}", "times": "횟수 {:g}번", "minutes": "시간 {:g}분"}
KINDS = {
    "도": "temp", "℃": "temp", "분": "minutes", "번": "times", "회": "times", "차례": "times",
    "시": "hour", "rpm": "rpm", "kg": "kg", "킬로": "kg", "키로": "kg",
}  # fmt: skip
COUNTS = {
    "열두": 12, "열한": 11, "열": 10, "아홉": 9, "여덟": 8, "일곱": 7, "여섯": 6, "다섯": 5, "네": 4, "세": 3, "두": 2, "한": 1,
}  # fmt: skip
UNITS = "|".join(KINDS)
HOURS = re.compile(rf"(\d+(?:\.\d+)?|{'|'.join(COUNTS)})\s*시간(?:\s*(반|\d+)(?:\s*분)?)?")
WORDS = re.compile(rf"({'|'.join(COUNTS)})\s*({UNITS})")
DIGITS = re.compile(rf"(\d+(?:\.\d+)?)\s*({UNITS})?", re.IGNORECASE)


@dataclass(frozen=True)
class Gap:
    about: About
    fact: str  # 무엇을 찾았나
    question: str  # AI가 질문을 적지 않았을 때 쓸 말


def find_gaps(scenes: Sequence[dict], assumed: Iterable[Assumed], words: str) -> list[Gap]:
    """설계서에서 고객에게 확인할 만한 것을 찾는다. words는 고객이 한 말만 모은 글이다."""
    assumed = list(assumed)
    gaps = [gap for gap in (_long_wait(scenes), _ends_wet(scenes)) if gap]
    gaps += _hidden(scenes, words + "\n" + "\n".join(f"{item.what} {item.value}" for item in assumed))
    for item in assumed:
        gaps.append(Gap(item.about, f"{item.what}: {item.value} (정한 까닭: {item.why})", f"{item.what}: {item.value}. 이렇게 할까요?"))
    return gaps


# 끝난 뒤 ------------------------------------------------------------------


def _long_wait(scenes: Sequence[dict]) -> Gap | None:
    """일과 일 사이에 젖은 빨래가 가장 오래 기다리는 때. 첫 일을 시작하기 전은 아직 마른 빨래라 세지 않는다."""
    longest = (0, 0, 0, 0)
    for scene in scenes:
        hour, steps = _timeline(scene)
        for (_, _, end), (_, start, _) in zip(steps, steps[1:]):
            longest = max(longest, (start - end, hour, end, start))
    wait, hour, end, start = longest
    if wait < LONG_WAIT:
        return None
    left = f"{hour}시에 시작하면 {_clock(hour, end)}부터 {_clock(hour, start)}까지 젖은 빨래가 {_length(wait)} 동안 통에 남"
    return Gap("끝난 뒤", left + "는다", left + "아요. 그대로 둘까요, 다르게 할까요?")


def _ends_wet(scenes: Sequence[dict]) -> Gap | None:
    """마지막으로 물을 쓴 뒤의 탈수가 약하거나 없는 때."""
    for scene in scenes:
        hour, steps = _timeline(scene)
        works = [step for step, _, _ in steps]
        water = max((number for number, step in enumerate(works) if step["do"] in ("wash", "rinse")), default=None)
        spins = [_low(step["rpm"]) for step in works[water or 0 :] if step["do"] == "spin"]
        if (water is None and not spins) or max(spins, default=0) >= WEAK_SPIN:
            continue
        end = _clock(hour, steps[-1][2])
        how = f"가장 센 탈수가 {max(spins):g}이라" if spins else "탈수를 하지 않아"
        left = f"{hour}시에 시작하면 {how} 물이 많이 남은 채로 {end}에 끝나"
        return Gap("끝난 뒤", left + "고, 그 뒤에 할 일은 없다", left + "요. 그대로 둘까요, 나중에 더 탈수할까요?")
    return None


def _timeline(scene: dict) -> tuple[int, list[tuple[dict, int, int]]]:
    """장면이 기대하는 일을 (일, 시작, 끝)으로 편다. 시각은 시작 후 몇 분."""
    start, expect = read_scene(scene)
    now, steps = 0, []
    for step in expect.get("steps", ()):
        if "at" in step:
            at = _low(step["at"])
            now = (int(at[:2]) * 60 + int(at[3:]) - start.hour * 60) % DAY
        end = now + int(_low(step["times"]) * RINSE_MINUTES if step["do"] == "rinse" else _low(step["minutes"]))
        steps.append((step, now, end))
        now = end
    return start.hour, steps


def _low(value):
    return value[0] if isinstance(value, (list, tuple)) else value


def _clock(hour: int, minute: int) -> str:
    now = hour * 60 + minute
    return f"{now // 60 % 24:02d}:{now % 60:02d}"


def _length(minutes: int) -> str:
    hours, left = divmod(minutes, 60)
    return f"{hours}시간 {left}분" if left else f"{hours}시간"


# 숨은 값 ------------------------------------------------------------------


def _hidden(scenes: Sequence[dict], words: str) -> list[Gap]:
    """장면에 적힌 값 가운데 말에 나온 적 없는 것. 말한 값으로 계산한 값도 걸리므로 AI가 한 번 더 가린다."""
    said = heard(words)
    amounts: list[str] = []
    hours: list[str] = []
    for scene in scenes:
        for step in read_scene(scene)[1].get("steps", ()):
            for name in sorted(FIELDS[step["do"]], key=list(VALUES).index):
                if _low(step[name]) not in said[name]:
                    amounts.append(f"{NAMES[step['do']]} {VALUES[name].format(_low(step[name]))}")
            at = str(_low(step.get("at", "")))
            if at.endswith(":00") and int(at[:2]) not in said["hour"]:  # 정각이 아니면 걸린 시간을 더해 나온 시각이다
                hours.append(f"{NAMES[step['do']]} 시작 {int(at[:2])}시")
    gaps = []
    for about, found in (("얼마나", amounts), ("언제", hours)):
        if found:
            values = ", ".join(dict.fromkeys(found))
            gaps.append(Gap(about, f"고객의 말에 나온 적 없는 값: {values}", f"{values}. 이렇게 할까요?"))
    return gaps


def heard(words: str) -> dict[str, set[float]]:
    """말에 나온 숫자를 뜻에 따라 모은다. 단위가 없는 숫자는 무엇이든 될 수 있다고 본다."""
    found: dict[str, set[float]] = {name: set() for name in ("temp", "minutes", "times", "rpm", "hour", "kg")}
    words = re.sub(r"(?<=\d),(?=\d{3})", "", words).replace("반 시간", "30분")

    def hours(match: re.Match) -> str:
        number, more = match.groups()
        minutes = _number(number) * 60
        found["minutes"] |= {minutes, minutes + (30 if more == "반" else int(more or 0))}
        return " "

    def add(number: float, unit: str | None) -> None:
        if unit is None:
            for values in found.values():
                values.add(number)
        else:
            found[KINDS[unit]].add(number)

    words = HOURS.sub(hours, words)
    for number, unit in WORDS.findall(words):
        add(_number(number), unit)
    for number, unit in DIGITS.findall(words):
        add(float(number), unit.lower() or None)
    found["hour"] |= {(hour + 12) % 24 for hour in found["hour"] if hour <= 12}
    found["hour"] |= {hour for word, hour in (("자정", 0), ("정오", 12)) if word in words}
    return found


def _number(text: str) -> float:
    return float(COUNTS.get(text) or text)
