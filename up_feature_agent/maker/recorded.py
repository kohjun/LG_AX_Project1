"""AI 자리에 앉는 대역. AI가 연결되지 않았을 때 화면을 끝까지 보여 주려고, 미리 받아 둔 답을 그대로 낸다.

답(samples.json)은 지난 연습 때 Claude Sonnet이 같은 지시문으로 쓴 설계서와 코드를 옮긴 것이다.
준비한 말과 띄어쓰기, 문장부호만 다른 말까지 알아듣는다. 그 밖의 말은 닮았어도 지어내지 않고 모른다고 한다.
받은 코드는 진짜 AI의 답과 똑같이 검사와 시험을 거친다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from maker.model import Answer, NoAnswer
from maker.shapes import Design, Written

SAMPLES = Path(__file__).with_name("samples.json")


class NotPrepared(NoAnswer):
    """준비한 말이 아니다. 그다음에 무엇을 하면 되는지는 화면의 형편을 아는 Home이 덧붙인다."""

    def __str__(self) -> str:
        return "지금은 AI가 연결되어 있지 않아서, 미리 준비해 둔 말만 알아들어요."


class Recorded:
    name = "미리 준비한 답"

    def __init__(self, samples: list[dict] | None = None) -> None:
        self.samples = json.loads(SAMPLES.read_text(encoding="utf-8")) if samples is None else samples

    def ask(self, system: str, text: str, shape: type[Answer]) -> Answer:
        said = re.findall(r"<고객>\n(.*?)\n</고객>", text, re.DOTALL)
        sample = self.find(said[0]) if said else None
        if sample is None:
            raise NotPrepared
        if shape is Design:
            if "ask" in sample and len(said) == 1:
                return Design.model_validate(sample["ask"])
            if "ask" in sample and not _same(said[-1], sample["answer"]):
                raise NotPrepared
            return Design.model_validate(sample["design"])
        if shape is Written and "code" in sample and "<1번째 코드>" not in text:
            return Written(code=sample["code"], scenes=None, changed="")
        raise NoAnswer("준비해 둔 답이 여기까지입니다.")

    def find(self, request: str) -> dict | None:
        return next((sample for sample in self.samples if _same(request, sample["text"])), None)

    def requests(self) -> list[str]:
        return [sample["text"] for sample in self.samples]

    def answer(self, request: str) -> str:
        """이 말에 되물었을 때 준비해 둔 대답. 없으면 빈 글."""
        sample = self.find(request)
        return sample.get("answer", "") if sample else ""


def _same(one: str, other: str) -> bool:
    """띄어쓰기와 문장부호만 다른 같은 글인가. 닮은 정도는 보지 않는다. 숫자 하나, 낮과 밤처럼 글자 하나로도 뜻이 달라진다."""
    one, other = (re.sub(r"[\s.,!?~'\"]", "", text) for text in (one, other))
    return bool(one) and one == other
