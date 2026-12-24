"""고객의 말 → 설계서 → 되묻기 → 코드 → 검사 → 시험. 틀리면 까닭을 주고 두 번까지 다시 쓰게 한다.

시험을 통과하지 못한 기능은 고객에게 보이지 않는다. 통과해도 켜는 것은 고객이 정한다.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

from core.checker import check
from core.scenes import SceneResult, read_scene, run_scenes
from maker.gaps import find_gaps
from maker.guide import CHECK, DESIGN, WRITE
from maker.model import Model
from maker.shapes import Ask, Design, SceneCard, SecondLook, Written

FIXES = 2
MAX_ASKS = 2  # 고객에게 되묻는 것은 두 번까지
MAX_QUESTIONS = 3  # 한 번에 세 가지까지


@dataclass
class Talk:
    """고객과 나눈 말. 되물은 것과 대답이 차례로 쌓인다."""

    text: str
    turns: list[tuple[str, str]] = field(default_factory=list)

    def __str__(self) -> str:
        lines = [f"<고객>\n{_safe(self.text)}\n</고객>"]
        for asked, answered in self.turns:
            lines.append(f"<되물은 것>\n{_safe(asked)}\n</되물은 것>\n<고객>\n{_safe(answered)}\n</고객>")
        return "\n".join(lines)

    def words(self) -> str:
        """고객이 한 말만 이어 붙인 글. 내가 보기로 든 숫자를 고객이 말한 것으로 치지 않으려고 물은 것은 뺀다."""
        return "\n".join([self.text, *(answered for _, answered in self.turns)])


@dataclass(frozen=True)
class Try:
    """코드를 한 번 쓴 기록."""

    code: str
    problems: tuple[str, ...]
    changed: str = ""  # 장면을 고쳤다면 그 까닭
    results: tuple[SceneResult, ...] = ()  # 이 코드를 장면마다 돌린 결과. 검사기가 막았으면 비어 있다


@dataclass(frozen=True)
class Look:
    """코드를 쓰기 전에 한 번 더 살핀 것 하나."""

    about: str
    fact: str
    verdict: str  # 이미 말함, 상관없음, 묻기, 답 없음
    why: str = ""


@dataclass(frozen=True)
class Made:
    status: str  # 되묻는 중, 못 만듦, 시험 통과
    design: Design
    tries: tuple[Try, ...] = ()
    scenes: tuple[dict, ...] = ()
    results: tuple[SceneResult, ...] = ()
    why: str = ""
    looks: tuple[Look, ...] = ()

    @property
    def code(self) -> str:
        """시험을 통과한 코드만 내준다."""
        return self.tries[-1].code if self.status == "시험 통과" else ""


def make(
    model: Model, talk: Talk, tell: Callable[[str], None] = lambda status: None, look_twice: bool = True
) -> Made:
    """말 하나를 끝까지 처리한다. tell에는 요청의 상태가 바뀔 때마다 그 이름을 준다.

    look_twice를 끄면 AI가 스스로 물은 것만 묻는다. 한 번 더 살피기 전과 뒤의 점수를 견줄 때 쓴다.
    """
    design, looks = plan(model, talk), ()
    if look_twice and design.lane == "만들기" and len(talk.turns) < MAX_ASKS:
        design, looks = look_again(model, talk, design)
    if design.lane == "되묻기":
        tell("되묻는 중")
        return Made("되묻는 중", design, looks=looks)
    if design.lane == "못 만듦":
        tell("못 만듦")
        return Made("못 만듦", design, why=design.why)
    tell("설계됨")
    return replace(write(model, talk, design, tell), looks=looks)


def plan(model: Model, talk: Talk, asks: bool = True) -> Design:
    """설계서를 쓰게 한다. 시험할 수 없는 설계서면 까닭을 주고 한 번 더 쓰게 한다.

    asks를 끄면 되묻지 못하게 한다. 고객이 시킨 일이 아니라 쓰는 모습을 보고 스스로 고칠 때 그렇다.
    """
    said = str(talk)
    if not asks or len(talk.turns) >= MAX_ASKS:
        said += "\n\n더 되물을 수 없다. 아직 모르는 것은 고객의 말에 가장 가까운 쪽으로 정해 assumed에 적는다."
    design = model.ask(DESIGN, said, Design)
    wrong = _wrong_design(design)
    if wrong:
        again = f"{said}\n\n<지난 설계서>\n{design.model_dump_json()}\n</지난 설계서>\n이 설계서는 쓸 수 없다: {wrong}\n바로잡아 다시 쓴다."
        design = model.ask(DESIGN, again, Design)
        wrong = _wrong_design(design)
    if wrong:
        return design.model_copy(update={"lane": "못 만듦", "why": f"설계서를 쓰지 못했습니다: {wrong}"})
    return design


def look_again(model: Model, talk: Talk, design: Design) -> tuple[Design, tuple[Look, ...]]:
    """만들겠다는 설계서에서 고객이 말하지 않은 것을 찾아, 물어야 할 것이 있으면 되묻기로 바꾼다."""
    gaps = find_gaps([card.plain() for card in design.scenes], design.assumed, talk.words())
    if not gaps:
        return design, ()
    facts = "\n".join(f"{number}. [{gap.about}] {gap.fact}" for number, gap in enumerate(gaps, 1))
    text = f"{talk}\n\n<설계서>\n{_plan_only(design)}\n</설계서>\n\n<살필 것>\n{facts}\n</살필 것>"
    doubts = {doubt.number: doubt for doubt in model.ask(CHECK, text, SecondLook).doubts}
    looks, asks = [], []
    for number, gap in enumerate(gaps, 1):
        doubt = doubts.get(number)
        looks.append(Look(gap.about, gap.fact, doubt.verdict if doubt else "답 없음", doubt.why if doubt else ""))
        if doubt and doubt.verdict == "묻기":
            asks.append(Ask(about=gap.about, question=doubt.question.strip() or gap.question))
    if asks:
        design = design.model_copy(update={"lane": "되묻기", "asks": asks[:MAX_QUESTIONS]})
    return design, tuple(looks)


def write(
    model: Model,
    talk: Talk,
    design: Design,
    tell: Callable[[str], None] = lambda status: None,
    also: Callable[[str], Sequence[str]] | None = None,
) -> Made:
    """설계서대로 코드를 쓰게 하고 검사와 시험을 거친다.

    also는 장면을 모두 통과한 코드에 한 번 더 하는 시험이다(코드를 주면 틀린 것을 돌려준다). 쓰던 기능을 고칠 때 예전 것과 견주는 데 쓴다.
    """
    scenes = [card.plain() for card in design.scenes]
    tries: list[Try] = []
    while True:
        written = model.ask(WRITE, _order(talk, design, scenes, tries), Written)
        changed = ""
        if tries and written.scenes and not _wrong_scenes(written.scenes):  # 첫 코드에서는 장면을 바꿀 수 없다
            scenes, changed = [card.plain() for card in written.scenes], written.changed or "까닭을 적지 않음"
        checked = check(written.code)
        results = run_scenes(written.code, scenes) if checked.ok else []
        if checked.ok:
            tell("검사 통과")
        problems = [f"검사기가 막음. {problem}" for problem in checked.problems]
        problems += [f"[{result.title}] {problem}" for result in results for problem in result.problems]
        if also and checked.ok and not problems:
            problems += also(written.code)
        tries.append(Try(written.code, tuple(problems), changed, tuple(results)))
        if not problems:
            tell("시험 통과")
            return Made("시험 통과", design, tuple(tries), tuple(scenes), tuple(results))
        if len(tries) > FIXES:
            tell("못 만듦")
            why = f"{len(tries)}번 써 보았지만 시험을 통과하지 못했습니다. {problems[0]}"
            return Made("못 만듦", design, tuple(tries), tuple(scenes), tuple(results), why)


def _order(talk: Talk, design: Design, scenes: Sequence[dict], tries: Sequence[Try]) -> str:
    parts = [
        str(talk),
        f"<설계서>\n{_plan_only(design)}\n</설계서>",
        "<장면>\n" + "\n".join(map(_json, scenes)) + "\n</장면>",
    ]
    for number, old in enumerate(tries, 1):
        wrong = "\n".join(f"- {problem}" for problem in old.problems)
        parts.append(f"<{number}번째 코드>\n{old.code}\n</{number}번째 코드>\n<틀린 것>\n{wrong}\n</틀린 것>")
    parts.append("틀린 까닭을 찾아 고쳐 쓴다." if tries else "코드를 쓴다. scenes는 null, changed는 빈 글로 둔다.")
    return "\n\n".join(parts)


def _plan_only(design: Design) -> str:
    return _json(design.model_dump(include={"title", "said", "assumed"}))


def _wrong_design(design: Design) -> str:
    if design.lane == "되묻기" and not design.asks:
        return "되묻기인데 질문이 없음"
    if design.lane == "만들기" and not design.scenes:
        return "만들기인데 장면이 없음"
    return _wrong_scenes(design.scenes) if design.lane == "만들기" else ""


def _wrong_scenes(cards: Sequence[SceneCard]) -> str:
    try:
        for card in cards:
            read_scene(card.plain())
    except ValueError as error:
        return str(error)
    return ""


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _safe(text: str) -> str:
    """고객이 적은 글이 다른 칸인 척하지 못하게 꺾쇠를 바꾼다."""
    return text.replace("<", "〈").replace(">", "〉")
