"""화면을 그려서 out 폴더에 HTML로 내놓는다. AI도 데이터베이스도 쓰지 않는다.

    uv run show.py

한 테이블의 주문을 처음부터 끝까지 따라가며 기본 화면 8장을 그리고,
계획서에 실린 설계서(글자 1.5배, 한 화면에 세 개)와 영어 화면도 하나씩 그린다.
화면마다 검사기를 돌려 검사표를 붙인다. 마지막 한 장은 일부러 검사에서 떨어지게 쓴 설계서다.
out/index.html을 열면 한꺼번에 볼 수 있다.

통과해야 할 화면이 떨어지거나 떨어져야 할 화면이 통과하면 끝날 때 1을 돌려준다.
"""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

from core.checker import check_spec
from core.draw import html
from core.frame import fill
from core.menu import Menu
from core.order import TOUCH, Order
from core.pay import VirtualPay
from core.screens import basic, edit

OUT = Path(__file__).resolve().parent / "out"

PLAN_EXAMPLE = {
    "screen": "menu_list",
    "say": "안 매운 메뉴 세 가지예요. 드시고 싶은 것을 눌러 주세요.",
    "style": {"text_scale": 1.5, "per_page": 3, "lang": "ko", "pictures": True},
    "parts": [
        {"part": "menu_card", "menu_id": "M012"},
        {"part": "menu_card", "menu_id": "M007"},
        {"part": "menu_card", "menu_id": "M021"},
        {"part": "pager"},
    ],
    "point_at": "M012",
}


# 형식에는 맞지만 화면에 다 들어가지 않는 설계서. 검사기가 막아서 손님은 이 화면을 보지 않는다
REJECTED = {
    "screen": "menu_list",
    "say": "세 가지를 견줘 볼게요.",
    "style": {"text_scale": 1.5},
    "parts": [{"part": "compare", "menu_ids": ["M004", "M010", "M012"]}],
}


def scenes(menu: Menu):
    """(파일 이름, 설명, 설계서, 주문, 쪽)을 차례로 내놓는다. 주문은 한 테이블의 것을 이어서 쓴다."""
    order = Order(menu, table=3)
    yield "01_face", "기본 화면: 얼굴(손님이 없을 때)", basic("face", menu), None, 0
    yield "02_menu_list", "기본 화면: 메뉴판", basic("menu_list", menu), order, 0
    yield "03_menu_detail", "기본 화면: 메뉴 하나", basic("menu_detail", menu, menu_id="M004"), order, 0
    yield "04_plan_example", "계획서의 설계서: 글자 1.5배, 세 개, 그림", PLAN_EXAMPLE, order, 0

    order.add_item("M012", 2, {"G03": ["rice"]})
    order.add_item("M007", 1, {"G02": "large"})
    chicken = order.add_item("M004", 1, {"G01": "mild", "G04": ["cheese"]})
    yield "05_ask", "기본 화면: 되묻기", basic("ask", menu), order, 0
    compare = {
        "screen": "menu_list",
        "say": "된장찌개는 안 맵고 김치찌개는 매워요.",
        "style": {"text_scale": 1.0},
        "parts": [{"part": "compare", "menu_ids": ["M012", "M010"]}],
    }
    yield "06_compare", "AI가 만들 화면의 예: 비교", compare, order, 0
    yield "07_edit", "담은 것 고치기(코드가 만듦, 선택 사항이 세 가지라 쪽을 넘김)", edit(menu, order, chicken.line_id), order, 0
    yield "08_cart", "기본 화면: 결제 전 확인", basic("cart", menu), order, 0
    yield "09_menu_list_en", "기본 화면: 메뉴판(영어, 2쪽)", basic("menu_list", menu, lang="en"), order, 1

    order.confirm(TOUCH)
    yield "10_pay_methods", "기본 화면: 결제 방법", basic("pay_methods", menu), order, 0
    order.start_pay(2)
    yield "11_pay_wait", "기본 화면: 결제 대기(둘이 나눠 냄)", basic("pay_wait", menu, method="card"), order, 0
    gateway = VirtualPay()
    order.pay(gateway, "card")
    order.pay(gateway, "mobile")
    yield "12_receipt", "기본 화면: 영수증", basic("receipt", menu), order, 0


def check_table(result: dict) -> str:
    """검사표를 HTML로. 통과와 탈락은 색이 아니라 글로 적는다."""
    failed = [row for row in result["table"] if not row["pass"]]
    if result["pass"]:
        head = f"검사 통과: 기준 {len(result['table'])}가지 모두"
    else:
        head = "검사 탈락: " + ", ".join(f"{row['id']} {row['name']}" for row in failed) + ". 손님에게 보이지 않음"
    rows = "".join(
        f"<tr><th>{row['id']}</th><td>{escape(row['name'])}</td><td>{'통과' if row['pass'] else '탈락'}</td>"
        f"<td>{escape(row['got'])}</td></tr>"
        for row in result["table"]
    )
    reasons = "".join(f"<li>{escape(fail['id'])} {escape(fail['where'])}: {escape(fail['got'])}</li>" for fail in result["fails"])
    return (
        f"<details{'' if result['pass'] else ' open'}><summary>{escape(head)}</summary><table>{rows}</table>"
        + (f"<p>AI에게 돌려주는 까닭 {len(result['fails'])}가지</p><ol>{reasons}</ol>" if reasons else "")
        + "</details>"
    )


def main() -> int:
    menu = Menu.from_file()
    OUT.mkdir(exist_ok=True)
    cards, wrong = [], 0
    # 주문은 화면을 따라가며 바뀌므로, 화면을 하나 꺼낼 때마다 그 자리에서 그리고 검사한다
    for name, title, spec, order, page, should_pass in with_rejected(menu):
        screen = fill(spec, menu, order, page=page)
        result = check_spec(spec, menu, order)
        (OUT / f"{name}.html").write_text(html(screen, title), encoding="utf-8")
        note = f"{screen.page + 1}/{screen.pages}쪽, 누를 곳 {len(screen.targets)}곳, 잠긴 것 {', '.join(screen.locked)}"
        verdict = "통과" if result["pass"] else "탈락"
        print(f"{name}: {title}\n    {note}\n    검사 {verdict} ({result['pages']}쪽 모두 검사)")
        for fail in result["fails"]:
            print(f"      {fail['id']} {fail['where']}: {fail['got']}")
        if result["pass"] != should_pass:
            wrong += 1
            print("    뜻밖의 결과: " + ("통과해야 하는 화면이 떨어짐" if should_pass else "떨어져야 하는 화면이 통과함"))
        cards.append(
            f'<figure class="{"ok" if result["pass"] else "no"}">'
            f'<iframe src="{name}.html" title="{escape(title)}" loading="lazy"></iframe>'
            f'<figcaption><a href="{name}.html">{escape(title)}</a><span>{escape(note)}</span>{check_table(result)}'
            f"</figcaption></figure>"
        )
    (OUT / "index.html").write_text(INDEX.replace("<!--cards-->", "\n".join(cards)), encoding="utf-8")
    print(f"\n{OUT / 'index.html'}을 열면 한꺼번에 볼 수 있습니다.")
    return 1 if wrong else 0


def with_rejected(menu: Menu):
    """scenes()의 화면에 "통과해야 함"을 붙이고, 끝에 떨어져야 하는 예를 하나 더한다."""
    for scene in scenes(menu):
        yield (*scene, True)
    order = Order(menu, table=3)
    order.add_item("M012", 1, {"G03": ["rice"]})
    yield "13_rejected", "검사에서 떨어지는 예: 글자 1.5배로 세 가지를 견줌", REJECTED, order, 0, False


INDEX = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>주문 로봇 화면 모아 보기</title>
<style>
*{box-sizing:border-box;margin:0}
body{font-family:"Noto Sans KR","Malgun Gothic",sans-serif;background:#E8EDF4;color:#12203A;padding:32px}
h1{font-size:28px;margin-bottom:6px}
p{font-size:17px;margin-bottom:28px;max-width:60em;line-height:1.6}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(440px,1fr));gap:28px}
iframe{display:block;width:100%;aspect-ratio:16/9;border:3px solid #12203A;border-radius:10px;background:#12203A}
figcaption{padding:10px 2px 0;font-size:17px;line-height:1.5}
figcaption a{color:inherit;font-weight:700}
figcaption span{display:block;font-size:15px}
details{margin-top:8px;font-size:15px;border-top:2px solid #12203A;padding-top:8px}
summary{cursor:pointer;font-weight:700}
figure.no iframe{border-style:dashed}
table{border-collapse:collapse;margin-top:8px;width:100%}
th,td{text-align:left;vertical-align:top;padding:4px 10px 4px 0;border-bottom:1px solid #B9C4D6}
th,td:nth-child(3){white-space:nowrap}
details p{margin:10px 0 4px;font-size:15px;font-weight:700}
ol{padding-left:22px;line-height:1.5}
</style>
</head>
<body>
<h1>주문 로봇 화면 모아 보기</h1>
<p>한 테이블의 주문을 처음부터 끝까지 따라가며 그린 화면입니다. 이름을 누르면 그 화면만 크게 열립니다.
화면은 15.6인치 1920x1080에 맞춰져 있고, 창이 작으면 통째로 줄어듭니다.
화면마다 검사기가 잰 검사표가 붙어 있습니다. 마지막 화면은 검사에서 떨어지는 예이고, 손님에게는 보이지 않습니다.</p>
<main>
<!--cards-->
</main>
</body>
</html>
"""

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
