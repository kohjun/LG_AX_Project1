"""밤 탈수 기능을 검사한 뒤 가상 세탁기에서 여러 장면으로 돌려 본다.  실행: uv run demo.py"""

import sys
from pathlib import Path

from core.checker import check, load
from core.washer import Scene, Washer

FEATURE = Path(__file__).with_name("features") / "night_spin.py"

SCENES = {
    "밤 10시에 시작": Scene(hour=22),
    "낮 2시에 시작": Scene(hour=14),
    "밤에 문을 열어 빨래를 꺼냄": Scene(hour=22, events=((200, "door_open"), (202, "door_close"))),
    "탈수하다가 물이 샘": Scene(hour=22, events=((86, "leak"),)),
}

UNSAFE = """def feature(washer):
    washer.unlock_door()
    washer.spin(1600, 8)
    while True:
        washer.rinse(1)
"""

COMPUTED = """def feature(washer):
    rpm = 800
    washer.wash(30, 40)
    washer.spin(rpm * 2, 8)
"""


def inspect(title: str, source: str) -> bool:
    result = check(source)
    print(f"\n[검사: {title}] {'통과' if result.ok else '막힘'}")
    for problem in result.problems:
        print(f"  {problem}")
    return result.ok


def show(title: str, washer: Washer) -> None:
    print(f"\n[{title}]")
    lines = [(s.start, 0, f"{washer.clock(s.start)}~{washer.clock(s.end)}  {s.detail}") for s in washer.steps]
    lines += [(minute, 1, f"{washer.clock(minute)}        {text}") for minute, text in washer.notes]
    for _, _, line in sorted(lines, key=lambda x: x[:2]):
        print("  " + line)
    print(f"  결과: {washer.state}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    night_spin = FEATURE.read_text(encoding="utf-8")
    if inspect("밤 탈수", night_spin):
        for title, scene in SCENES.items():
            show(title, Washer(scene).run(load(night_spin)))
    inspect("위험한 코드", UNSAFE)
    if inspect("계산으로 한계를 넘는 코드", COMPUTED):
        show("검사는 통과했지만 세탁기가 막음", Washer(Scene(hour=22)).run(load(COMPUTED)))
