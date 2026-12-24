"""README.md에 넣는 그림을 만든다. 계획서 그림을 그리는 figs.py의 도구를 그대로 쓰고, 색만 화면과 같은 LG 색으로 바꾼다.

    cd 문서/원본/doc
    uv run --project ../../.. python readme_figs.py    # ../../../assets/ 에 flow.svg, night-spin.svg, roadmap.svg

README는 어두운 바탕에서도 읽히므로 그림마다 흰 바탕을 깐다. 글꼴은 보는 컴퓨터의 것을 쓴다.
"""

import re
from pathlib import Path

import figs
from figs import INK, SUB, ar, ln, r, svg, t

RED, GREY, WARM, PINK = "#A50034", "#5a6275", "#F0ECE4", "#F7E6EC"  # Heritage Red, 글자 회색, Warm Grey, 옅은 붉은색
figs.B, figs.O, figs.BT, figs.OT = RED, GREY, WARM, PINK  # 계획서 그림의 파랑과 주황 자리에 넣는다
OUT = Path(__file__).resolve().parents[3] / "assets"
FONT = "'LG Smart UI','Noto Sans KR','Malgun Gothic','Apple SD Gothic Neo',sans-serif"


def FLOW() -> str:
    """고객의 말이 세탁기 기능이 되는 길. 차례가 있는 일곱 걸음."""
    o, W, H, G, Y = [], 128, 80, 14, 58
    steps = [
        ("고객의 말", ["“밤에는 살살", "탈수해 줘”"], "#fff"),
        ("설계서", ["말한 값, 정한 값,", "시험할 장면"], PINK),
        ("코드 쓰기", ["세탁기가 할 일을", "코드로 새로 씀"], PINK),
        ("안전 검사", ["허용한 문법과", "동작만 통과"], WARM),
        ("가상 세탁기 시험", ["장면마다 돌려", "한 일을 견줌"], WARM),
        ("고객 승낙", ["시간표를 보고", "넣기 / 넣지 않기"], "#fff"),
        ("설치", ["마음에 안 들면", "한 번에 되돌리기"], INK),
    ]
    for i, (name, sub, fill) in enumerate(steps):
        x, dark = i * (W + G), fill == INK
        o += [r(x, Y, W, H, fill, INK if fill == "#fff" else None, 8, 1.4), t(x + W / 2, Y + 28, name, 15, "#fff" if dark else INK, 700, "middle")]
        o += [t(x + W / 2, Y + 49 + j * 16, s, 11.5, "#d9dbe3" if dark else SUB, 400, "middle") for j, s in enumerate(sub)]
        if i:
            o += [ar(x - G + 1, Y + H / 2, x - 1, Y + H / 2, INK, 1.6, 4)]

    def over(a: int, b: int, label: str, c: str) -> list[str]:
        x1, x2 = a * (W + G), b * (W + G) + W
        return [ln(x1, Y - 14, x2, Y - 14, c, 2.4), t((x1 + x2) / 2, Y - 24, label, 13, c, 700, "middle")]

    o += over(1, 2, "AI가 씀 (K-EXAONE)", RED) + over(3, 4, "AI를 모르는 코드가 확인", INK) + over(5, 5, "사람이 정함", INK)

    def back(a: int, b: int, label: str) -> list[str]:
        xa, xb, yb = a * (W + G) + W / 2, b * (W + G) + W / 2, Y + H
        return [ln(xa, yb, xa, yb + 24, SUB), ln(xa, yb + 24, xb, yb + 24, SUB), ar(xb, yb + 24, xb, yb + 2, SUB, 1.4, 4), t((xa + xb) / 2, yb + 42, label, 12, SUB, 400, "middle")]

    o += back(1, 0, "모호하면 되물음") + back(4, 2, "틀리면 까닭을 알려 주고 두 번까지 다시 씀")
    yl = Y + H + 62
    o += [r(0, yl, 980, 46, INK, None, 8), t(18, yl + 29, "잠긴 부분", 15, "#fff", 700)]
    o += [t(104, yl + 29, "문 잠금 · 최고 온도 · 최대 회전수 · 누수와 과열 멈춤 · 본체 조작 우선", 13.5, "#fff")]
    o += [t(962, yl + 29, "AI가 쓴 코드는 건드리지 못함", 12.5, "#ffc59e", 700, "end")]
    return svg(980, yl + 46, o, "고객의 말이 세탁기 기능이 되는 길")


def ROADMAP() -> str:
    """BUILD 세 개가 core 하나 위에 쌓이는 모습과 지금 있는 자리."""
    o, W, G = [], 316, 16
    cols = [
        ("BUILD 01", "세탁기가 새 기능을 배운다", "만듦", ["말 → 코드 → 검사 → 시험 → 승낙 → 설치", "3D 세탁기와 휴대폰 화면", "기록(PostgreSQL)과 알림(n8n, Slack)", "채점표 30문제로 점수 기록"]),
        ("BUILD 02", "세탁기가 스스로 나아진다", "지금 여기", ["설치와 되돌리기를 데이터베이스로 (됨)", "쓰는 모습을 보고 먼저 고쳐 오기", "도구 서버(FastMCP), 꾸러미 서명", "직원용 웹(React, Node.js, Firebase)"]),
        ("BUILD 03", "가전끼리 함께 움직인다", "다음", ["에어컨, 그다음 냉장고", "LangGraph로 에이전트 나누기", "학습 모델, 로컬 모델과 비교", "앱(Flutter)과 창구(FastAPI), AWS"]),
    ]
    for i, (build, goal, where, items) in enumerate(cols):
        x, now = i * (W + G), where == "지금 여기"
        o += [t(x, 22, build, 13, RED, 700), t(x, 44, goal, 16, INK, 700)]
        o += [r(x + W - 74, 8, 74, 22, RED if now else WARM, None, 11), t(x + W - 37, 23.5, where, 11.5, "#fff" if now else SUB, 700, "middle")]
        for j, item in enumerate(items):
            o += [r(x, 58 + j * 34, W, 28, WARM, None, 6), t(x + 12, 77 + j * 34, item, 12.5, INK, 500)]
    y = 58 + 4 * 34 + 6
    o += [r(0, y, 980, 46, INK, None, 8), t(18, y + 29, "core", 15, "#fff", 700), t(70, y + 29, "안전 검사기 · 가상 가전 · 시험 실행기 · 설치와 되돌리기", 13.5, "#fff")]
    o += [t(962, y + 29, "처음 만든 것을 끝까지 씀", 12.5, "#ffc59e", 700, "end")]
    return svg(980, y + 46, o, "BUILD 01부터 03까지 하나의 core 위에 쌓이는 모습")


def alone(drawn: str) -> str:
    """계획서(HTML) 안에 넣던 svg를 혼자 서는 파일로 바꾼다. 이름 공간, 크기, 글꼴, 흰 바탕을 더한다."""
    x, y, w, h = (float(n) for n in re.search(r'viewBox="([^"]+)"', drawn).group(1).split())
    pad = 16
    head = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x - pad:g} {y - pad:g} {w + 2 * pad:g} {h + 2 * pad:g}" width="{w + 2 * pad:g}" height="{h + 2 * pad:g}" font-family="{FONT}"'
    paper = f'<rect x="{x - pad:g}" y="{y - pad:g}" width="{w + 2 * pad:g}" height="{h + 2 * pad:g}" fill="#fff"/>'
    return re.sub(r"^<svg viewBox=\"[^\"]+\"([^>]*)>", lambda found: f"{head}{found.group(1)}>{paper}", drawn, count=1) + "\n"


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, drawn in (("flow", FLOW()), ("night-spin", figs.NIGHT()), ("roadmap", ROADMAP())):
        (OUT / f"{name}.svg").write_text(alone(drawn), encoding="utf-8", newline="\n")
        print(f"{name}.svg")
