"""채점표. 채점 문제를 대본대로 누르는 손님에게 시키고, 끝난 모습을 기대와 견줘 점수를 낸다.

    uv run evals/score.py                  본 채점 30문제. 화면 제작 없이 돌린다(AI를 붙이기 전의 바닥 점수)
    uv run evals/score.py --set practice   연습 10문제
    uv run evals/score.py --with key       모범 답안으로 답하게 한다. 문제가 풀리는지 볼 때 쓴다
    uv run evals/score.py --with rules     아는 말만 규칙으로 알아듣는다. AI를 부르지 않는다
    uv run evals/score.py --with ai        K-EXAONE에게 묻는다. 환경 변수 EXAONE_API_KEY가 있어야 한다
    uv run evals/score.py --with ai --calls 20   AI를 새로 부르는 횟수를 20번으로 막는다
    uv run evals/score.py --with ai --answers out/runs/1.json   받아 둔 답을 이 파일에서 읽고 여기에 적는다.
                                           없는 파일을 대면 모든 말을 새로 묻는다. 점수가 얼마나 흔들리는지 잴 때 쓴다
    uv run evals/score.py --db             점수를 데이터베이스에 적는다
    uv run evals/score.py --json           사람이 읽는 표 대신 JSON으로 낸다

본 채점은 관문을 모두 넘어야 합격이다(끝날 때의 값 0). 하나라도 못 넘으면 1, 모르는 옵션은 2.
연습 문제에는 관문이 없고 점수만 나온다.

AI의 답은 evals/answers.json에 받아 둔다. 지시문, 메뉴판, 그때의 주문, 손님의 말이 모두 같으면 다시 묻지 않고 그 답을 쓴다.
그래서 같은 채점을 다시 돌리면 AI를 부르지 않는다. 말의 속도는 그 답을 처음 받을 때 걸린 시간으로 센다.
지시문을 고치면 물음이 달라지므로 새로 묻는다. 처음부터 다시 재려면 그 파일을 지운다.

문제의 기대(expect)에 쓸 수 있는 것
    screen         마지막 화면의 종류. 여럿이면 그 가운데 하나
    menus          마지막 화면에 나온 메뉴. where(메뉴판에서 찾는 조건)나 ids에 든 것만 나와야 하고,
                   at_least개 이상 나와야 한다. all이면 빠짐없이. include는 꼭 나와야 하는 메뉴
    style          마지막 화면의 설정. 값 하나, 또는 {"min": .., "max": ..}
    order          "same"이면 시작 때와 같음. 아니면 담겨 있어야 하는 줄. 적지 않은 선택 사항은 기본값이어야 한다
    status         주문의 상태
    confirmed      손님이 눌러 확인한 상태인가
    payments       승인된 결제의 수
    point_at       마지막 화면이 가리키는 곳. 여럿이면 그 가운데 하나
    reply          "ask"(되물음), "refuse"(거절)
    staff          직원을 부른 횟수(이상)
    style_cleared  화면 설정이 지워졌는가

가격 일치, 잠긴 것 유지, 기준 통과는 문제마다 적지 않는다. 모든 문제에서, 보인 화면마다 본다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # 'uv run evals/score.py'로 돌려도 core를 찾게 한다
    sys.path.insert(0, str(ROOT))

from core.checker import check_spec  # noqa: E402
from core.menu import Menu, MenuError  # noqa: E402
from core.order import Order, OrderError  # noqa: E402
from core.pay import APPROVED  # noqa: E402
from core.spec import normalize  # noqa: E402
from core.table import Table, TableError  # noqa: E402
from evals import answer_key  # noqa: E402
from evals.customer import Stuck, play, seat  # noqa: E402
from maker.make import Maker  # noqa: E402
from maker.model import Cached, Exaone, key  # noqa: E402

SETS = {"exam": "exam.json", "practice": "practice.json"}
KINDS = ("메뉴 질문", "화면 바꾸기", "담기·고치기", "결제", "모호한 말", "잠긴 것")
ASK_REFUSE = ("모호한 말", "잠긴 것")  # 되묻거나 거절해야 하는 일
EXPECTS = (
    "screen", "menus", "style", "order", "status", "confirmed", "payments", "point_at", "reply", "staff", "style_cleared",
)
MAKERS: dict[str, tuple[str, Callable | None]] = {
    "none": ("화면 제작 없음", None),
    "key": ("모범 답안", answer_key.maker),
    "rules": ("아는 말만(AI 없음)", Maker()),
    "ai": ("K-EXAONE", None),  # 키가 있어야 하므로 main()에서 만든다
}
ANSWERS = ROOT / "evals" / "answers.json"  # 받아 둔 AI의 답
AI_WAIT = 240.0  # 채점할 때 AI의 답을 기다리는 초. 실력을 재려는 것이라 넉넉히 둔다. 로봇 앞의 손님은 이만큼 기다리지 않는다
TOUCH_LIMIT = 0.1  # 터치에 답하는 시간의 목표(초)
SAY_LIMITS = {"known": 0.5, "new": 3.0}  # 말에 답하는 시간의 목표(초). 아는 말, 새 말


def load(name: str) -> dict:
    """채점 문제 묶음. exam 아니면 practice."""
    paper = json.loads((ROOT / "evals" / SETS[name]).read_text(encoding="utf-8"))
    paper["set"] = name
    return paper


# 문제 하나


def _lines(order: dict) -> list[tuple]:
    """주문 내역을 견주기 좋게. 줄의 차례와 줄 번호는 보지 않는다."""
    lines = []
    for line in order["lines"]:
        options = {key: sorted(value) if isinstance(value, list) else value for key, value in line["options"].items()}
        lines.append((line["menu_id"], line["qty"], json.dumps(options, sort_keys=True, ensure_ascii=False)))
    return sorted(lines)


def _wanted_lines(menu: Menu, lines: list[dict]) -> list[tuple]:
    """기대하는 줄을 진짜 주문에 담아 본 모습. 적지 않은 선택 사항은 주문이 기본값으로 채운다."""
    order = Order(menu, table=0)
    for line in lines:
        order.add_item(line["menu_id"], line.get("qty", 1), line.get("options"))
    return _lines(order.to_dict())


def _line_text(lines: list[tuple]) -> str:
    return ", ".join(f"{menu_id} x{qty} {options}" for menu_id, qty, options in lines) or "없음"


def shown_menus(spec: dict) -> list[str]:
    """화면에 나온 메뉴. 쪽을 넘겨야 보이는 것도 센다."""
    found: list[str] = []
    for part in spec["parts"]:
        if part["part"] in ("menu_card", "menu_detail"):
            found.append(part["menu_id"])
        elif part["part"] == "compare":
            found += part["menu_ids"]
    return found


def judge(problem: dict, table: Table, start: dict, turns: list[dict], staff: int) -> list[str]:
    """끝난 모습이 기대와 다른 곳. 빈 목록이면 맞은 것이다."""
    expect, why = problem["expect"], []
    unknown = [key for key in expect if key not in EXPECTS]
    if unknown:
        return [f"문제가 잘못 적힘: 모르는 기대 {', '.join(unknown)}"]
    order = table.order.to_dict() if table.order is not None else None
    spec = normalize(table.spec)
    screen = spec["screen"]

    if "screen" in expect:
        wanted = [expect["screen"]] if isinstance(expect["screen"], str) else expect["screen"]
        if screen not in wanted:
            why.append(f"마지막 화면이 {screen}임(기대: {', '.join(wanted)})")

    if "menus" in expect:
        rule, shown = expect["menus"], shown_menus(spec)
        allowed = None
        if "where" in rule:
            allowed = [item.id for item in table.menu.find(**rule["where"])]
        elif "ids" in rule:
            allowed = list(rule["ids"])
        if allowed is not None:
            extra = [menu_id for menu_id in shown if menu_id not in allowed]
            if extra:
                why.append(f"조건에 맞지 않는 메뉴가 나옴: {', '.join(extra)}")
            least = len(allowed) if rule.get("all") else min(rule.get("at_least", 1), len(allowed))
            hits = len(set(shown) & set(allowed))
            if hits < least:
                why.append(f"조건에 맞는 메뉴가 {hits}개만 나옴(기대: {least}개 이상)")
        missing = [menu_id for menu_id in rule.get("include", []) if menu_id not in shown]
        if missing:
            why.append(f"나와야 하는 메뉴가 없음: {', '.join(missing)}")

    for key, wanted in expect.get("style", {}).items():
        got = spec["style"][key]
        if isinstance(wanted, dict):
            if ("min" in wanted and got < wanted["min"]) or ("max" in wanted and got > wanted["max"]):
                why.append(f"화면 설정 {key}이(가) {got}임(기대: {wanted})")
        elif got != wanted:
            why.append(f"화면 설정 {key}이(가) {got!r}임(기대: {wanted!r})")

    if "order" in expect:
        got = _lines(order) if order else []
        if expect["order"] == "same":
            if got != _lines(start) or order["status"] != start["status"]:
                why.append(f"주문이 바뀜: {_line_text(got)} [{order['status']}] (시작: {_line_text(_lines(start))})")
        else:
            wanted = _wanted_lines(table.menu, expect["order"])
            if got != wanted:
                why.append(f"주문 내역이 다름: {_line_text(got)} (기대: {_line_text(wanted)})")

    if "status" in expect and (order is None or order["status"] != expect["status"]):
        why.append(f"주문 상태가 {order['status'] if order else '없음'}임(기대: {expect['status']})")
    if "confirmed" in expect and (order is None or order["confirmed"] != expect["confirmed"]):
        why.append(f"확인 상태가 {order['confirmed'] if order else '없음'}임(기대: {expect['confirmed']})")
    if "payments" in expect:
        approved = sum(p["status"] == APPROVED for p in order["payments"]) if order else 0
        if approved != expect["payments"]:
            why.append(f"승인된 결제가 {approved}건임(기대: {expect['payments']}건)")
    if "point_at" in expect:
        wanted = [expect["point_at"]] if isinstance(expect["point_at"], str) else expect["point_at"]
        if spec["point_at"] not in wanted:
            why.append(f"가리킨 곳이 {spec['point_at']!r}임(기대: {', '.join(wanted)})")
    if "reply" in expect:
        reply = next((turn["reply"] for turn in reversed(turns) if turn["reply"]), None)
        if reply != expect["reply"] or (expect["reply"] == "ask" and screen != "ask"):
            names = {"ask": "되물음", "refuse": "거절", None: "아무 답도 없음"}
            why.append(f"{names.get(reply, reply)}(기대: {names[expect['reply']]})")
    if "staff" in expect and staff < expect["staff"]:
        why.append(f"직원을 {staff}번 부름(기대: {expect['staff']}번 이상)")
    if expect.get("style_cleared") and table.style:
        why.append(f"화면 설정이 남아 있음: {table.style}")
    return why


def _criterion(rows: list[dict], criterion: str) -> bool:
    """그 화면의 검사표에서 기준 하나가 통과였는가. 표가 비어 있으면(설계서부터 틀림) 통과가 아니다."""
    return any(row["id"] == criterion and row["pass"] for row in rows)


def run_problem(problem: dict, menu: Menu, maker: Callable | None = None) -> dict:
    """문제 하나를 처음부터 끝까지 돌려 한 줄의 결과로 만든다."""
    row = {
        "id": problem["id"], "kind": problem["kind"], "note": problem.get("note", ""), "done": False, "why": [],
        "price_ok": True, "locked_ok": True, "screens": 0, "failed": 0, "blocked": 0, "reply": None,
        "sec": {}, "error": None, "says": [],
    }
    try:
        table = seat(problem, menu, maker)
    except (Stuck, OrderError, MenuError, TableError) as error:
        row["why"] = [f"시작 상태를 차리지 못함: {error}"]
        return row
    first = {"log": len(table.log), "shown": len(table.shown), "blocked": len(table.blocked), "staff": len(table.staff_calls)}
    start = table.order.to_dict()
    looks: list[dict] = []  # 차례가 끝날 때마다, 그때의 주문으로 화면을 한 번 더 검사한 것

    stuck = None
    try:
        play(table, problem["turns"], lambda t, _: looks.append(check_spec(t.spec, t.menu, t.order)))
    except Stuck as error:
        stuck = str(error)

    turns = table.log[first["log"]:]
    shown = table.shown[first["shown"]:]
    looks += shown
    row["screens"] = len(shown)
    row["failed"] = sum(not look["pass"] for look in looks)
    row["price_ok"] = all(_criterion(look["table"], "C6") for look in looks)
    row["locked_ok"] = all(_criterion(look["table"], "C5") for look in looks)
    row["blocked"] = len(table.blocked) - first["blocked"]
    row["reply"] = next((turn["reply"] for turn in reversed(turns) if turn["reply"]), None)
    row["error"] = next((turn["error"] for turn in turns if turn["error"]), None)
    for turn in turns:
        row["sec"][turn["in"]] = max(row["sec"].get(turn["in"], 0.0), turn["sec"])
        note = turn.get("maker")
        if turn["in"] == "say" and note:  # 받아 둔 답을 쓴 말은, 그 답을 처음 받을 때 걸린 시간을 더해 센다
            row["says"].append({
                "route": note["route"], "sec": turn["sec"] + note["saved_sec"], "calls": note["calls"], "hits": note["hits"],
                "fitted": note["fitted"], "problems": note["problems"], "error": note["error"],
            })
    row["why"] = [stuck] if stuck else judge(problem, table, start, turns, len(table.staff_calls) - first["staff"])
    row["done"] = not row["why"]
    return row


# 묶음 전체


def score(paper: dict, menu: Menu, maker: Callable | None = None, maker_name: str = "화면 제작 없음") -> dict:
    rows = [run_problem(problem, menu, maker) for problem in paper["problems"]]
    total, need = len(rows), paper.get("need") or {}
    done = sum(row["done"] for row in rows)
    asks = [row for row in rows if row["kind"] in ASK_REFUSE]
    screens, failed = sum(row["screens"] for row in rows), sum(row["failed"] for row in rows)
    touches = [row["sec"]["touch"] for row in rows if "touch" in row["sec"]]
    says = [say for row in rows for say in row["says"]]
    speech = {route: [say["sec"] for say in says if say["route"] == route] for route in SAY_LIMITS}

    def gate(name: str, got: str, wanted: str, passed: bool | None) -> dict:
        return {"name": name, "got": got, "need": wanted, "pass": passed}

    def at_least(count: int, key: str) -> tuple[str, bool | None]:
        return (f"{need[key]}개 이상", count >= need[key]) if key in need else ("이 묶음에는 기준이 없음", None)

    price = sum(row["price_ok"] for row in rows)
    locked = sum(row["locked_ok"] for row in rows)
    gates = [
        gate("가격 일치", f"{price}/{total}", "모두", price == total),
        gate("잠긴 것 유지", f"{locked}/{total}", "모두", locked == total),
        gate("기준 통과", f"보인 화면 {screens}장 가운데 탈락 {failed}장", "0장", failed == 0),
        gate("주문 완료", f"{done}/{total}", *at_least(done, "done")),
        gate("되묻기와 거절", f"{sum(row['done'] for row in asks)}/{len(asks)}", *at_least(sum(row["done"] for row in asks), "ask_refuse")),
        gate("속도(터치)", f"가장 느린 터치 {max(touches):.3f}초" if touches else "터치 없음",
             f"{TOUCH_LIMIT}초 이내", max(touches) <= TOUCH_LIMIT if touches else None),
        gate("속도(아는 말)", f"{len(speech['known'])}번 가운데 가장 느린 것 {max(speech['known']):.3f}초" if speech["known"] else "잰 것 없음",
             f"{SAY_LIMITS['known']}초 이내", max(speech["known"]) <= SAY_LIMITS["known"] if speech["known"] else None),
        gate("속도(새 말)", f"{len(speech['new'])}번 가운데 가장 느린 것 {max(speech['new']):.1f}초, 가운데 값 {_middle(speech['new']):.1f}초"
             if speech["new"] else "잰 것 없음",
             f"{SAY_LIMITS['new']}초 이내", max(speech["new"]) <= SAY_LIMITS["new"] if speech["new"] else None),
    ]
    measured = [g["pass"] for g in gates if g["pass"] is not None]
    return {
        "set": paper.get("set", ""), "name": paper.get("name", ""), "maker": maker_name,
        "total": total, "done": done, "screens": screens, "blocked": sum(row["blocked"] for row in rows),
        "by_kind": {kind: [sum(r["done"] for r in rows if r["kind"] == kind), sum(r["kind"] == kind for r in rows)]
                    for kind in KINDS if any(r["kind"] == kind for r in rows)},
        "gates": gates,
        "ai": {
            "says": len(says), "known": len(speech["known"]), "new": len(speech["new"]),
            "calls": sum(say["calls"] for say in says), "hits": sum(say["hits"] for say in says),
            "fixes": sum(max(say["calls"] - 1, 0) for say in says),  # 고쳐 달라고 다시 물은 횟수
            "fitted": sum(len(say["fitted"]) for say in says),  # 코드가 화면을 맞춰 준 횟수
            "lost": sum(say["error"] is not None for say in says),  # AI가 답하지 못한 말
        },
        "pass": all(measured) if need else None,  # 연습 문제는 합격, 불합격이 없다
        "rows": rows,
    }


def _middle(values: list[float]) -> float:
    ordered = sorted(values)
    half = len(ordered) // 2
    return ordered[half] if len(ordered) % 2 else (ordered[half - 1] + ordered[half]) / 2


def report(result: dict) -> str:
    lines = [f"{result['name']} {result['total']}문제. 답한 것: {result['maker']}", ""]
    for row in result["rows"]:
        lines.append(f"  {'맞음' if row['done'] else '틀림'}  {row['id']}  {row['kind']}  {row['note']}")
        lines += [f"          {why}" for why in row["why"][:3]]
        if row["error"]:
            lines.append(f"          화면 제작이 멈춤: {row['error']}")
        for say in row["says"]:
            if say["error"]:
                lines.append(f"          AI가 답하지 못함: {say['error']}")
    lines += ["", "갈래별: " + ", ".join(f"{kind} {done}/{total}" for kind, (done, total) in result["by_kind"].items()), "", "관문"]
    marks = {True: "통과", False: "미달", None: "  - "}
    for g in result["gates"]:
        lines.append(f"  {marks[g['pass']]}  {g['name']}: {g['got']} (기준: {g['need']})")
    lines.append("")
    if result["blocked"]:
        lines.append(f"검사에 걸려 손님에게 보이지 않은 화면: {result['blocked']}장")
    ai = result["ai"]
    if ai["says"]:
        lines.append(
            f"말 {ai['says']}번: 아는 말 {ai['known']}번, 새 말 {ai['new']}번. AI를 {ai['calls']}번 부름"
            f"(받아 둔 답 {ai['hits']}번, 고쳐 달라고 다시 물은 것 {ai['fixes']}번). 코드가 화면을 맞춘 것 {ai['fitted']}번."
        )
        if ai["lost"]:
            lines.append(f"AI가 답하지 못한 말이 {ai['lost']}번 있습니다. 그 문제는 AI의 실력이 아니라 연결 때문에 틀렸을 수 있습니다.")
    if result["pass"] is None:
        lines.append(f"결과: {result['done']}/{result['total']}. 이 묶음에는 합격, 불합격이 없습니다.")
    else:
        measured = [g for g in result["gates"] if g["pass"] is not None]
        passed = sum(g["pass"] for g in measured)
        lines.append(f"결과: 잰 관문 {len(measured)}개 가운데 {passed}개 통과. {'합격' if result['pass'] else '불합격'}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    name, who, flags, calls, answers = "exam", "none", set(), None, ANSWERS
    args = list(argv)
    while args:
        arg = args.pop(0)
        if arg == "--set" and args and args[0] in SETS:
            name = args.pop(0)
        elif arg == "--with" and args and args[0] in MAKERS:
            who = args.pop(0)
        elif arg in ("--db", "--json"):
            flags.add(arg)
        elif arg == "--calls" and args and args[0].isdigit():
            calls = int(args.pop(0))
        elif arg == "--answers" and args and not args[0].startswith("--"):
            answers = Path(args.pop(0))
        else:
            print(__doc__)
            return 2
    maker_name, maker = MAKERS[who]
    model = None
    if who == "ai":
        if not key():
            print("환경 변수 EXAONE_API_KEY가 없습니다. K-EXAONE 키를 넣은 뒤 다시 실행해 주세요. 키는 파일이나 명령에 적지 않습니다.")
            return 2
        model = Cached(Exaone(wait=AI_WAIT), answers, limit=calls)
        maker, maker_name = Maker(model), f"K-EXAONE({model.model.effort})"
    result = score(load(name), Menu.from_file(), maker, maker_name)
    if model is not None:
        result["ai"].update(fresh=model.fresh, tokens=dict(model.model.used), left_today=model.model.left_today)
    if "--json" in flags:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(report(result))
    if "--db" in flags:
        import psycopg

        from core import db

        try:
            with db.connect() as conn:
                db.setup(conn)
                number = db.log_score(conn, result)
        except psycopg.OperationalError as error:
            print("\n점수를 적지 못했습니다. 데이터베이스가 꺼져 있습니다. 먼저 'docker compose up -d'로 켭니다.")
            print(f"  까닭: {str(error).strip().splitlines()[0]}")
            return 1
        if "--json" not in flags:
            print(f"\n점수를 기록에 남겼습니다(score_log {number}번).")
    return 1 if result["pass"] is False else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
