"""말 한마디를 넣어 화면 제작이 어떻게 답하는지 본다.

    uv run -m maker "국물 있는 거 뭐 있어요?"
    uv run -m maker "비빔밥 하나 주세요" "글자가 너무 작아요" "계산이요"       한 손님이 이어서 한 말
    uv run -m maker --rules "비빔밥 하나 주세요"                             AI 없이 아는 말만

환경 변수 EXAONE_API_KEY가 있으면 새 말을 K-EXAONE에게 묻는다. 없으면 아는 말만 알아듣는다.
마지막 화면은 out/said.html에 그려 둔다.
"""

from __future__ import annotations

import sys
from pathlib import Path

from core.draw import html
from core.menu import Menu
from core.table import Table
from maker.make import Maker
from maker.model import connected

ROUTES = {"known": "아는 말(규칙)", "new": "새 말(AI)", "none": "새 말인데 AI가 없음"}
OUT = Path(__file__).resolve().parent.parent / "out"


def main(argv: list[str]) -> int:
    rules = "--rules" in argv
    says = [arg for arg in argv if arg != "--rules"]
    if not says or any(say.startswith("--") for say in says):
        print(__doc__)
        return 2
    model = None if rules else connected()
    table = Table(Menu.from_file(), maker=Maker(model))
    table.start()
    print(f"AI: {model.name + '(' + model.effort + ')' if model else '없음. 아는 말만 알아듣습니다'}")
    for say in says:
        turn = table.hear(say)
        note = turn["maker"] or {}
        print(f'\n손님: "{say}"')
        print(f"  갈래: {ROUTES.get(note.get('route'), '화면 제작이 멈춤')}, {turn['sec']:.1f}초, AI를 {note.get('calls', 0)}번 부름")
        print(f"  한 일: {', '.join(note.get('did', [])) or '없음'}")
        for each in note.get("fitted", []):
            print(f"  코드가 화면을 맞춤: {each}")
        for each in note.get("problems", []):
            print(f"  AI에게 돌려보낸 까닭: {each}")
        if note.get("error") or turn["error"]:
            print(f"  문제: {note.get('error') or turn['error']}")
        print(f"  화면: {turn['screen']}, 건넨 말: {table.screen().say or '없음'}")
        order = table.order
        print("  담은 것: " + (", ".join(f"{line['name']} {line['qty']}개" for line in order.to_dict()["lines"]) or "없음"))
    OUT.mkdir(exist_ok=True)
    (OUT / "said.html").write_text(html(table.screen(), "화면 제작이 낸 화면"), encoding="utf-8")
    print(f"\n마지막 화면을 {OUT / 'said.html'}에 그렸습니다.")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
