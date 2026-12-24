"""말 한마디로 기능 만들어 보기.

  uv run -m maker "밤에는 살살 탈수해 줘"                            # K-EXAONE으로
  uv run -m maker "밤에는 살살 탈수해 줘" --model claude-opus-5-6    # Claude로
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core.package import save
from maker.make import MAX_ASKS, Made, Talk, make
from maker.model import DEFAULT, Busy, Declined, Model, NoAnswer, Offline, SignInNeeded, named

MADE = Path(__file__).parent.parent / "made"


def main() -> int:
    options = argparse.ArgumentParser(prog="uv run -m maker", description="말 한마디로 세탁기 기능을 만든다")
    options.add_argument("text", help="원하는 기능")
    options.add_argument("--model", default=DEFAULT, help=f"쓸 AI. claude로 시작하면 Claude, 아니면 K-EXAONE (기본 {DEFAULT})")
    given = options.parse_args()
    model = named(given.model)
    try:
        made = talk_and_make(model, Talk(given.text))
    except (SignInNeeded, NoAnswer, Busy, Offline, Declined) as error:
        print(error)
        return 1
    show(made)
    if made.code:
        folder = save(MADE, made.design.id, made.design.title, made.code, made.scenes, given.text)
        print(f"\n저장한 곳: {folder}\n아직 가전에 켜지 않았습니다. 켜는 것은 고객이 정합니다.")
    print("쓴 토큰: " + ", ".join(f"{name} {count:,}" for name, count in model.tokens.items()))
    return 0


def talk_and_make(model: Model, talk: Talk) -> Made:
    def tell(status: str) -> None:
        print(f"[{status}]")

    print("[접수]")
    made = make(model, talk, tell)
    while made.status == "되묻는 중" and len(talk.turns) < MAX_ASKS:
        questions = "\n".join(f"- {ask.question}" for ask in made.design.asks)
        print(questions)
        try:
            answer = input("대답: ").strip()
        except EOFError:
            print("(대답이 없어 여기서 멈춥니다)")
            return made
        talk.turns.append((questions, answer or "알아서 해 줘."))
        made = make(model, talk, tell)
    return made


def show(made: Made) -> None:
    print(f"\n{made.design.title}")
    for value in made.design.assumed:
        print(f"  AI가 정한 것: {value.what} = {value.value} ({value.why})")
    for look in made.looks:
        print(f"  살핀 것: {look.fact} → {look.verdict}{f' ({look.why})' if look.why else ''}")
    for number, old in enumerate(made.tries, 1):
        changed = f" 장면을 고침: {old.changed}" if old.changed else ""
        print(f"  {number}번째 코드: {old.problems[0] if old.problems else '통과'}{changed}")
    if made.why:
        print(f"  만들지 못했습니다. {made.why}")
    if not made.code:
        return
    print(f"\n{made.code}")
    for result in made.results:
        print(f"\n  [{result.title}]")
        for step in result.washer.steps:
            print(f"    {result.washer.clock(step.start)}~{result.washer.clock(step.end)} {step.detail}")
        for minute, text in result.washer.notes:
            print(f"    {result.washer.clock(minute)} {text}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
