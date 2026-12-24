"""기본 화면을 지금 메뉴판으로 모두 그려서 검사한다. AI는 쓰지 않는다.

    uv run check.py           # 검사 보고서를 사람이 읽게
    uv run check.py --json    # 다른 프로그램이 읽게(n8n 등)
    uv run check.py --db      # 메뉴판을 파일이 아니라 데이터베이스에서 읽는다

메뉴나 품절을 바꾼 뒤에 돌려 본다. 기본 화면은 AI가 실패했을 때 물러날 자리라서 언제나 통과해야 한다.
통과하지 못한 화면이 하나라도 있으면 끝날 때 1을 돌려준다.
"""

from __future__ import annotations

import json
import sys

from core.checker import check_spec
from core.menu import Menu
from core.screens import samples
from core.spec import LANGS
from core.textsize import criteria


def run(menu: Menu) -> dict:
    """기본 화면을 상황마다, 언어마다 검사한다."""
    rows = []
    for lang in LANGS:
        for name, spec, order in samples(menu, lang):
            result = check_spec(spec, menu, order)
            rows.append({"screen": name, "lang": lang, "pages": result["pages"], "pass": result["pass"],
                         "fails": result["fails"]})
    failed = [row for row in rows if not row["pass"]]
    return {"pass": not failed, "checked": len(rows), "pages": sum(row["pages"] for row in rows),
            "failed": failed, "rows": rows}


def report(result: dict) -> str:
    rules = criteria()
    screen = rules["screen"]
    lines = [
        f"기본 화면 검사. 화면 {screen['diagonal_inch']}인치 {screen['width_px']}x{screen['height_px']}, 기준 "
        + ", ".join(f"{cid} {rule['name']}" for cid, rule in rules["criteria"].items()),
        "",
    ]
    for row in result["rows"]:
        mark = "통과" if row["pass"] else "탈락"
        lines.append(f"  {mark}  {row['lang']}  {row['screen']}  ({row['pages']}쪽)")
        for fail in row["fails"]:
            lines.append(f"          {fail['id']} {fail['where']}: {fail['got']} / 기준: {fail['need']}")
    lines.append("")
    lines.append(f"{result['checked']}가지 상황, {result['pages']}쪽 가운데 탈락 {len(result['failed'])}가지")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    unknown = [arg for arg in argv if arg not in ("--json", "--db")]
    if unknown:
        print(__doc__)
        return 2
    if "--db" in argv:
        from core import db

        with db.connect() as conn:
            menu = db.load_menu(conn)
    else:
        menu = Menu.from_file()
    result = run(menu)
    if "--json" in argv:
        print(json.dumps({key: result[key] for key in ("pass", "checked", "pages", "failed")}, ensure_ascii=False, indent=2))
    else:
        print(report(result))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
