"""켜 둔 기능을 함께 돌려 보기. 새 기능을 넣기 전에, 이미 켜 둔 기능들과 같은 장면에서 나란히 돌려 부딪히는지 본다.

지금의 세탁기는 한 번 돌 때 기능 하나만 돈다. 고객이 이름으로 부르거나 '내 기능' 버튼으로 고른다.
그래서 지금 부딪히는 것은 두 가지다.
  - 같은 이름: 이름이 같은데 하는 일이 다르다. 이름으로 부르면 어느 쪽이 돌지 고객이 알 수 없다.
  - 같은 일: 이름은 달라도 모든 장면에서 똑같이 움직인다. 같은 기능을 두 번 넣는 것이다.
넣을지는 고객이 정한다. 여기서는 찾아서 알려 주기만 한다.

기능 여럿이 한 번에 함께 돌게 되면(예약, 가전 여러 대) 같은 순간에 다른 명령을 내리는 것도 여기서 견준다. 돌려 본 결과(Ran)는 그때도 그대로 쓴다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from core.checker import Rejected
from core.scenes import run_scenes
from core.setup import BROKEN, FILES, Refused, read_feature, read_setup

SAME_NAME = "같은 이름"
SAME_WORK = "같은 일"
Ran = tuple  # 한 장면에서 세탁기가 한 일: (끝난 상태, 한 일들, 알림들)


@dataclass(frozen=True)
class Clash:
    kind: str  # SAME_NAME이나 SAME_WORK
    id: str  # 부딪힌, 이미 켜 둔 기능
    title: str

    def text(self) -> str:
        """고객에게 보일 말."""
        if self.kind == SAME_NAME:
            return f"이미 켜 둔 기능과 이름이 같은데 하는 일이 달라요. 둘 다 두면 '{self.title}'라고 부를 때 먼저 넣은 쪽이 돌아요."
        return f"이미 켜 둔 '{self.title}' 기능과 모든 장면에서 똑같이 움직여요. 같은 기능을 하나 더 넣게 돼요."


def clashes(home: Path, package: Path, *, book=None) -> list[Clash]:
    """꾸러미(package)를 세탁기(home)에 켜 둔 기능들과 함께 돌려 보고, 부딪히는 것을 켜 둔 차례대로 준다.

    새 기능과 켜 둔 기능을, 두 기능이 통과했던 장면 모두에서 돌려 세탁기가 한 일을 견준다.
    꾸러미를 읽을 수 없으면 빈 목록이다(그런 꾸러미는 어차피 넣을 때 거절된다). 꺼낼 수 없는 켜 둔 기능은 돌 수도 없으니 건너뛴다.
    """
    try:
        files = {name: (package / name).read_bytes() for name in FILES}
        card = json.loads(files["feature.json"])
        new, title, code = card["featureId"], card["title"], files["feature.py"].decode("utf-8")
        scenes = _starts(json.loads(files["scenes.json"]))
        found = []
        for other in read_setup(home, book=book).features:
            if other.id == new:  # 같은 기능의 새 버전이다. 넣으면 예전 것을 바꾸므로 부딪히지 않는다
                continue
            try:
                kept, passed = read_feature(home, other.id, book=book)
            except Refused:
                continue
            both = [*scenes, *_starts(passed)]
            same_work = bool(both) and ran(code, both) == ran(kept, both)
            if same_work:
                found.append(Clash(SAME_WORK, other.id, other.title))
            elif _called(title) == _called(other.title):
                found.append(Clash(SAME_NAME, other.id, other.title))
        return found
    except (Refused, Rejected, *BROKEN):
        return []


def ran(code: str, scenes: list[dict]) -> list[Ran]:
    """코드를 장면마다 새 세탁기에서 돌려, 세탁기가 한 일을 장면 차례대로 준다."""
    return [
        (
            result.washer.state,
            tuple((step.start, step.end, step.action, step.value) for step in result.washer.steps),
            tuple(result.washer.notes),
        )
        for result in run_scenes(code, scenes)
    ]


def _starts(scenes: list) -> list[dict]:
    """장면의 처음 모습만 남긴다. 기대한 결과는 그 기능의 것이라 다른 기능을 돌릴 때는 보지 않는다.

    장면은 기대하는 것이 하나는 있어야 읽히므로 끝나는 상태만 적어 둔다. 맞았는지는 보지 않고 세탁기가 한 일만 견준다.
    """
    return [{"title": scene["title"], "start": scene.get("start", {}), "expect": {"state": "END"}} for scene in scenes]


def _called(title: str) -> str:
    """이름으로 부를 때 같은 이름인가를 볼 글. 띄어쓰기와 부호, 대소문자는 보지 않는다(말로 부르면 들리지 않는다)."""
    return "".join(letter for letter in str(title).casefold() if letter.isalnum())
