"""시험 실행기. 기능을 정해 둔 장면마다 돌려 보고, 기대한 일과 다른 점을 찾는다.

장면은 JSON으로 적는다. 적지 않은 것은 채점하지 않는다.

  {"title": "밤 10시에 시작",
   "start":  {"hour": 22, "weekday": "수", "load_kg": 4, "events": [[200, "door_open"]]},
   "expect": {"steps":   [{"do": "spin", "rpm": 400, "minutes": 5},
                          {"do": "spin", "rpm": 1200, "minutes": 8, "at": "07:00"}],
              "notices": ["07:08"], "sound": false, "state": "END"}}

steps는 순서와 값이 모두 같아야 한다. at이 없으면 앞일이 끝나자마자 시작해야 한다.
notices는 알림이 온 시각을 모두 적은 것이다. 시각은 시작한 뒤 처음 오는 그 시각을 뜻하고,
["15:08", "15:11"]처럼 적으면 그 사이면 된다. 값도 "minutes": [22, 23]처럼 적을 수 있다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from core.checker import load
from core.washer import DAY, RINSE_MINUTES, Scene, Washer

FIELDS = {  # 동작마다 적어야 하는 값
    "wash": {"temp", "minutes"},
    "rinse": {"times"},
    "spin": {"rpm", "minutes"},
    "tumble": {"minutes"},
}
TEXT = {
    "wash": "세탁 {temp}도 {minutes}분",
    "rinse": "헹굼 {times}번",
    "spin": "탈수 {rpm} {minutes}분",
    "tumble": "뒤집기 {minutes}분",
}
VALUE = {"wash": "temp", "spin": "rpm"}
NOTICE = "알림: "


@dataclass(frozen=True)
class SceneResult:
    title: str
    problems: tuple[str, ...]
    washer: Washer

    @property
    def ok(self) -> bool:
        return not self.problems


def run_scenes(source: str, scenes: Sequence[dict], appliances: Sequence[str] = ("washer",)) -> list[SceneResult]:
    """검사를 통과한 코드를 장면마다 새 세탁기에서 돌린다. 통과하지 못한 코드면 Rejected가 난다."""
    if tuple(appliances) != ("washer",):
        raise NotImplementedError("지금은 세탁기 하나만 돌려 볼 수 있습니다.")
    feature = load(source, appliances)
    results = []
    for scene in scenes:
        start, expect = read_scene(scene)
        washer = Washer(start).run(feature)
        results.append(SceneResult(scene["title"], tuple(_compare(washer, expect)), washer))
    return results


def read_scene(scene: dict) -> tuple[Scene, dict]:
    """장면을 읽는다. 잘못 적은 칸을 조용히 넘기면 채점이 헐거워지므로 모두 오류로 알린다."""
    title = scene.get("title")
    _only(scene, {"title", "start", "expect"}, title)
    start = dict(scene.get("start", {}))
    start["events"] = tuple((minute, name) for minute, name in start.get("events", ()))
    expect = scene["expect"]
    _only(expect, {"steps", "notices", "sound", "state"}, title)
    if not expect:
        raise ValueError(f"{title}: 기대하는 것이 없음")
    for step in expect.get("steps", ()):
        if step.get("do") not in FIELDS or step.keys() - {"do", "at"} != FIELDS[step["do"]]:
            raise ValueError(f"{title}: 잘못 적은 일 {step}")
        for name in FIELDS[step["do"]]:
            low, high = _range(step[name])
            if not low <= high:
                raise ValueError(f"{title}: 앞뒤가 바뀐 값 {step}")
        if "at" in step:
            _window(step["at"], 0)
    for at in expect.get("notices", ()):
        _window(at, 0)
    return Scene(**start), expect


def _only(given: dict, allowed: set[str], title: object) -> None:
    if given.keys() - allowed:
        raise ValueError(f"{title}: 모르는 칸 {sorted(given.keys() - allowed)}")


# 견주기 -------------------------------------------------------------------


def _compare(washer: Washer, expect: dict) -> list[str]:
    problems = []
    state = expect.get("state", "END")
    if washer.state != state:
        problems.append(f"{state}로 끝나야 하는데 {washer.state}: {washer.reason}")
    if "steps" in expect:
        problems += _compare_steps(washer, expect["steps"])
    if "notices" in expect:
        problems += _compare_notices(washer, expect["notices"])
    if "sound" in expect:
        sounds = [text == "소리 켬" for _, text in washer.notes if text in ("소리 켬", "소리 끔")]
        if not sounds or sounds[-1] is not expect["sound"]:
            now = "정하지 않음" if not sounds else "켬" if sounds[-1] else "끔"
            problems.append(f"소리를 {'켜야' if expect['sound'] else '꺼야'} 하는데 {now}")
    return problems


def _compare_steps(washer: Washer, expected: Sequence[dict]) -> list[str]:
    done = work_of(washer)
    end = 0
    for number, want in enumerate(expected, 1):
        wanted = text_of(want)
        if number > len(done):
            return [f"{number}번째 일 '{wanted}'을 하지 않음"]
        have = done[number - 1]
        did = text_of(have)
        if have["do"] != want["do"] or not all(_inside(have[name], want[name]) for name in FIELDS[want["do"]]):
            return [f"{number}번째 일이 '{wanted}'이어야 하는데 '{did}'"]
        low, high = _window(want["at"], washer.scene.hour) if "at" in want else (end, end)
        if not low <= have["start"] <= high:
            when = washer.clock(low) if low == high else f"{washer.clock(low)}~{washer.clock(high)}"
            return [f"{number}번째 일 '{did}'이 {when}에 시작해야 하는데 {_when(washer, have['start'])}에 시작함"]
        end = have["end"]
    return [f"시키지 않은 일 '{text_of(extra)}'을 함" for extra in done[len(expected) : len(expected) + 1]]


def _range(value: float | Sequence[float]) -> tuple[float, float]:
    low, high = value if isinstance(value, (list, tuple)) else (value, value)
    return low, high


def _inside(number: float, value: float | Sequence[float]) -> bool:
    low, high = _range(value)
    return low <= number <= high


def text_of(work: dict) -> str:
    """일 하나를 사람이 읽는 말로. 예: 탈수 1200 8분"""
    values = {name: "~".join(f"{end:g}" for end in dict.fromkeys(_range(work[name]))) for name in FIELDS[work["do"]]}
    return TEXT[work["do"]].format(**values)


def work_of(washer: Washer) -> list[dict]:
    """세탁기가 한 일. 쉬지 않고 이어서 한 같은 일은 하나로 센다(헹굼 한 번을 두 번 = 헹굼 두 번)."""
    work: list[dict] = []
    for step in washer.steps:
        if step.action not in FIELDS:
            continue
        last = work[-1] if work else None
        same = last and (last["do"], last["value"], last["end"]) == (step.action, step.value, step.start)
        if not same:
            last = {"do": step.action, "value": step.value, "start": step.start}
            work.append(last)
        last["end"] = step.end
        last["minutes"] = step.end - last["start"]
        last["times"] = last["minutes"] / RINSE_MINUTES
        if step.action in VALUE:
            last[VALUE[step.action]] = step.value
    return work


def _compare_notices(washer: Washer, expected: Sequence) -> list[str]:
    came = [minute for minute, text in washer.notes if text.startswith(NOTICE)]
    windows = [_window(at, washer.scene.hour) for at in expected]
    if len(came) == len(windows) and all(low <= minute <= high for minute, (low, high) in zip(came, windows)):
        return []
    want = ", ".join(at if isinstance(at, str) else "~".join(at) for at in expected) or "없음"
    return [f"알림이 {want}이어야 하는데 {', '.join(_when(washer, minute) for minute in came) or '없음'}"]


def _window(at: str | Sequence[str], hour: int) -> tuple[int, int]:
    """시각을 시작 후 몇 분인지로 바꾼다. 24시간 안의 시각만 적을 수 있다."""
    ends = [at, at] if isinstance(at, str) else list(at)
    if len(ends) != 2 or not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", end) for end in ends):
        raise ValueError(f"시각은 07:00이나 ['07:00', '07:05']처럼 적어야 함: {at}")
    low, high = ((int(end[:2]) * 60 + int(end[3:]) - hour * 60) % DAY for end in ends)
    return low, high


def _when(washer: Washer, minute: int) -> str:
    return washer.clock(minute) + (" (하루 뒤)" if minute >= DAY else "")
