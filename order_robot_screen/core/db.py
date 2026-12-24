"""데이터베이스(PostgreSQL)에 메뉴판, 주문, 결제, 화면 기록을 두는 곳.

    uv run -m core.db setup    표를 만들고 data/menu.json의 메뉴판을 넣는다
    uv run -m core.db menu     데이터베이스에 든 메뉴판을 보여 준다
    uv run -m core.db audit    적힌 주문의 돈이 맞는지 점검한다
    uv run -m core.db scores   적어 둔 채점 점수를 보여 준다

주소는 환경 변수 ORDER_ROBOT_DB에서 읽고, 없으면 docker-compose.yml의 개발용 주소를 쓴다.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from core.menu import Menu, MenuError
from core.money import is_amount, won
from core.order import Order

DEV_URL = "postgresql://robot:robot_dev@127.0.0.1:5433/order_robot"  # 이 PC 안에서만 열리는 개발용
SCHEMA = Path(__file__).with_name("schema.sql")

MENU_TABLES = (
    "menu_options", "menu_tags", "menu_allergens", "menu_items", "choice_allergens", "option_choices",
    "option_groups", "tags", "allergens", "spicy_labels", "categories", "meta",
)


def connect(url: str | None = None, schema: str | None = None) -> psycopg.Connection:
    """연결한다. schema를 주면 그 이름의 방을 따로 만들어 그 안에서만 일한다(시험용)."""
    url = url or os.environ.get("ORDER_ROBOT_DB") or DEV_URL
    conn = psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=3)
    if schema:
        conn.execute(sql.SQL("create schema if not exists {}").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("set search_path to {}").format(sql.Identifier(schema)))
    return conn


def setup(conn: psycopg.Connection) -> None:
    """표를 만든다. 이미 있으면 그대로 둔다."""
    conn.execute(SCHEMA.read_text(encoding="utf-8"))


# 메뉴판


def save_menu(conn: psycopg.Connection, menu: Menu) -> None:
    """메뉴판을 통째로 바꿔 넣는다. 주문 기록은 건드리지 않는다."""
    data = menu.to_dict()
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(sql.SQL("truncate {} cascade").format(sql.SQL(", ").join(map(sql.Identifier, MENU_TABLES))))
        cur.execute("insert into meta values ('note', %s)", [data["note"]])
        cur.executemany(
            "insert into categories values (%s, %s, %s, %s)",
            [(c["id"], c["ko"], c["en"], i) for i, c in enumerate(data["categories"])],
        )
        cur.executemany(
            "insert into spicy_labels values (%s, %s, %s)",
            [(i, s["ko"], s["en"]) for i, s in enumerate(data["spicy_labels"])],
        )
        cur.executemany(
            "insert into allergens values (%s, %s, %s)",
            [(a["ko"], a["en"], i) for i, a in enumerate(data["allergens"])],
        )
        cur.executemany("insert into tags values (%s, %s)", [(t, i) for i, t in enumerate(data["tags"])])

        groups, items = data["option_groups"], data["items"]
        cur.executemany(
            "insert into option_groups values (%s, %s, %s, %s, %s, %s)",
            [(g["id"], g["ko"], g["en"], g["kind"], g.get("default"), i) for i, g in enumerate(groups)],
        )
        cur.executemany(
            "insert into option_choices values (%s, %s, %s, %s, %s, %s)",
            [(g["id"], c["id"], c["ko"], c["en"], c["extra"], i) for g in groups for i, c in enumerate(g["choices"])],
        )
        cur.executemany(
            "insert into choice_allergens values (%s, %s, %s)",
            [(g["id"], c["id"], name) for g in groups for c in g["choices"] for name in c["allergens"]],
        )
        cur.executemany(
            "insert into menu_items values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (m["id"], m["ko"], m["en"], m["category"], m["price"], m["spicy"], m["desc_ko"], m["desc_en"], m["sold_out"])
                for m in items
            ],
        )
        cur.executemany("insert into menu_allergens values (%s, %s)", [(m["id"], a) for m in items for a in m["allergens"]])
        cur.executemany(
            "insert into menu_tags values (%s, %s, %s)", [(m["id"], t, i) for m in items for i, t in enumerate(m["tags"])]
        )
        cur.executemany(
            "insert into menu_options values (%s, %s, %s)",
            [(m["id"], g, i) for m in items for i, g in enumerate(m["options"])],
        )


def load_menu(conn: psycopg.Connection) -> Menu:
    """데이터베이스의 메뉴판을 읽는다. 읽은 자료는 Menu가 다시 한번 검사한다."""

    def rows(query: str) -> list[dict]:
        return conn.execute(query).fetchall()

    def grouped(query: str) -> dict:
        """첫 칸을 열쇠로 묶는다. 열쇠가 두 칸이면 튜플."""
        out: dict = {}
        for row in rows(query):
            *key, value = row.values()
            out.setdefault(key[0] if len(key) == 1 else tuple(key), []).append(value)
        return out

    note = rows("select value from meta where key = 'note'")
    choice_allergens = grouped(
        "select ca.group_id, ca.choice_id, ca.allergen from choice_allergens ca"
        " join allergens a on a.name = ca.allergen order by a.sort"
    )
    choices: dict[str, list[dict]] = {}
    for c in rows("select * from option_choices order by group_id, sort"):
        choices.setdefault(c["group_id"], []).append(
            {"id": c["id"], "ko": c["name_ko"], "en": c["name_en"], "extra": c["extra"],
             "allergens": choice_allergens.get((c["group_id"], c["id"]), [])}
        )
    menu_allergens = grouped(
        "select ma.menu_id, ma.allergen from menu_allergens ma join allergens a on a.name = ma.allergen order by a.sort"
    )
    menu_tags = grouped("select menu_id, tag from menu_tags order by sort")
    menu_options = grouped("select menu_id, group_id from menu_options order by sort")

    return Menu({
        "note": note[0]["value"] if note else "",
        "categories": [
            {"id": c["id"], "ko": c["name_ko"], "en": c["name_en"]} for c in rows("select * from categories order by sort")
        ],
        "spicy_labels": [{"ko": s["name_ko"], "en": s["name_en"]} for s in rows("select * from spicy_labels order by level")],
        "allergens": [{"ko": a["name"], "en": a["name_en"]} for a in rows("select * from allergens order by sort")],
        "tags": [t["name"] for t in rows("select * from tags order by sort")],
        "option_groups": [
            {"id": g["id"], "ko": g["name_ko"], "en": g["name_en"], "kind": g["kind"],
             **({"default": g["default_choice"]} if g["default_choice"] is not None else {}),
             "choices": choices.get(g["id"], [])}
            for g in rows("select * from option_groups order by sort")
        ],
        "items": [
            {"id": m["id"], "ko": m["name_ko"], "en": m["name_en"], "category": m["category"], "price": m["price"],
             "spicy": m["spicy"], "allergens": menu_allergens.get(m["id"], []), "tags": menu_tags.get(m["id"], []),
             "options": menu_options.get(m["id"], []), "desc_ko": m["desc_ko"], "desc_en": m["desc_en"],
             "sold_out": m["sold_out"]}
            for m in rows("select * from menu_items order by id")
        ],
    })


def set_price(conn: psycopg.Connection, menu_id: str, price: int) -> None:
    if not is_amount(price):
        raise MenuError(f"가격 {price!r}은 0 이상의 정수여야 함")
    done = conn.execute("update menu_items set price = %s where id = %s", (price, menu_id))
    if done.rowcount != 1:
        raise MenuError(f"메뉴판에 없는 번호: {menu_id!r}")


def set_sold_out(conn: psycopg.Connection, menu_id: str, sold_out: bool = True) -> None:
    done = conn.execute("update menu_items set sold_out = %s where id = %s", (bool(sold_out), menu_id))
    if done.rowcount != 1:
        raise MenuError(f"메뉴판에 없는 번호: {menu_id!r}")


# 주문과 결제


def save_order(conn: psycopg.Connection, order: Order) -> int:
    """주문의 지금 상태를 적는다. 처음 적을 때 번호를 받아 order.id에 넣는다.

    주문 내역은 지금 것으로 바꿔 적고, 결제 시도는 새로 생긴 것만 이어 적는다.
    """
    state = order.to_dict()
    with conn.transaction(), conn.cursor() as cur:
        if order.id is None:
            cur.execute(
                "insert into orders (table_no, status, total) values (%s, %s, %s) returning id",
                (state["table"], state["status"], state["total"]),
            )
            order.id = cur.fetchone()["id"]
        else:
            cur.execute(
                "update orders set table_no = %s, status = %s, total = %s, updated_at = now() where id = %s",
                (state["table"], state["status"], state["total"], order.id),
            )
            if cur.rowcount != 1:
                raise LookupError(f"데이터베이스에 없는 주문: {order.id}")

        cur.execute("delete from order_lines where order_id = %s", [order.id])
        cur.executemany(
            "insert into order_lines values (%s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (order.id, line["line_id"], line["menu_id"], line["name"], line["qty"], line["unit_price"],
                 Jsonb(line["options"]), line["option_text"])
                for line in state["lines"]
            ],
        )
        cur.execute("select count(*) as n from payments where order_id = %s", [order.id])
        written = cur.fetchone()["n"]
        cur.executemany(
            "insert into payments (order_id, seq, share, amount, method, status, approval_no)"
            " values (%s, %s, %s, %s, %s, %s, %s)",
            [
                (order.id, seq, p["share"], p["amount"], p["method"], p["status"], p["approval_no"])
                for seq, p in enumerate(state["payments"])
                if seq >= written
            ],
        )
    return order.id


def read_order(conn: psycopg.Connection, order_id: int) -> dict:
    """적힌 주문을 읽는다. 기록을 보는 용도이며 Order로 되살리지는 않는다."""
    order = conn.execute("select * from orders where id = %s", [order_id]).fetchone()
    if order is None:
        raise LookupError(f"데이터베이스에 없는 주문: {order_id}")
    order["lines"] = conn.execute("select * from order_lines where order_id = %s order by line_id", [order_id]).fetchall()
    order["payments"] = conn.execute("select * from payments where order_id = %s order by seq", [order_id]).fetchall()
    return order


def audit(conn: psycopg.Connection) -> list[str]:
    """적힌 주문의 돈이 맞는지 점검한다. 문제가 없으면 빈 목록."""
    problems = []
    for row in conn.execute(
        "select o.id, o.total, coalesce(sum(l.qty * l.unit_price), 0) as lines_total"
        " from orders o left join order_lines l on l.order_id = o.id"
        " group by o.id having o.total <> coalesce(sum(l.qty * l.unit_price), 0) order by o.id"
    ):
        problems.append(f"주문 {row['id']}: 합계 {row['total']}이 내역의 합 {row['lines_total']}과 다름")
    for row in conn.execute(
        "select o.id, o.status, o.total, coalesce(sum(p.amount) filter (where p.status = '승인'), 0) as paid"
        " from orders o left join payments p on p.order_id = o.id group by o.id"
        " having coalesce(sum(p.amount) filter (where p.status = '승인'), 0) > o.total"
        "     or (o.status = '결제 끝' and coalesce(sum(p.amount) filter (where p.status = '승인'), 0) <> o.total)"
        " order by o.id"
    ):
        problems.append(f"주문 {row['id']}({row['status']}): 결제된 금액 {row['paid']}이 합계 {row['total']}과 맞지 않음")
    return problems


# 화면 기록


def log_screen(
    conn: psycopg.Connection, table: int, spec: dict, passed: bool, fails: list | tuple = (), order_id: int | None = None
) -> int:
    """손님에게 보여 주려던 화면 설계서와 검사 결과를 적는다."""
    row = conn.execute(
        "insert into screen_log (table_no, order_id, spec, passed, fails) values (%s, %s, %s, %s, %s) returning id",
        (table, order_id, Jsonb(spec), bool(passed), Jsonb(list(fails))),
    ).fetchone()
    return row["id"]


def log_score(conn: psycopg.Connection, result: dict) -> int:
    """채점 결과(evals.score.score가 돌려준 것)를 적는다. 문제별로는 맞았는지와 틀린 까닭만 남긴다."""
    rows = [{key: row[key] for key in ("id", "kind", "done", "why", "reply", "error")} for row in result["rows"]]
    row = conn.execute(
        "insert into score_log (set_name, maker, total, done, passed, gates, rows) values (%s, %s, %s, %s, %s, %s, %s) "
        "returning id",
        (result["set"], result["maker"], result["total"], result["done"], result["pass"], Jsonb(result["gates"]), Jsonb(rows)),
    ).fetchone()
    return row["id"]


def scores(conn: psycopg.Connection, set_name: str | None = None, limit: int = 20) -> list[dict]:
    """적힌 점수를 최근 것부터."""
    return conn.execute(
        "select id, at, set_name, maker, total, done, passed, gates, rows from score_log "
        "where %s::text is null or set_name = %s order by id desc limit %s",
        (set_name, set_name, limit),
    ).fetchall()


# 알림함과 기록 보기


def add_alert(conn: psycopg.Connection, note: dict, via: str | None = None) -> int:
    """알림 하나를 알림함에 넣는다. note는 core.notify가 만든 것."""
    row = conn.execute(
        "insert into alert_log (kind, table_no, text, facts, via) values (%s, %s, %s, %s, %s) returning id",
        (str(note["kind"]), note.get("table"), str(note.get("text") or ""), Jsonb(note.get("facts") or {}),
         via or note.get("via") or "direct"),
    ).fetchone()
    return row["id"]


def alerts(conn: psycopg.Connection, limit: int = 50) -> list[dict]:
    """알림함을 최근 것부터."""
    return conn.execute("select id, at, kind, table_no, text, facts, via from alert_log order by id desc limit %s", (limit,)).fetchall()


def orders(conn: psycopg.Connection, limit: int = 30) -> list[dict]:
    """적힌 주문을 최근 것부터. 담은 것은 한 줄 글로."""
    return conn.execute(
        "select o.id, o.table_no, o.status, o.total, o.updated_at, "
        "coalesce((select string_agg(l.name_ko || ' ' || l.qty, ', ' order by l.line_id) from order_lines l where l.order_id = o.id), '') as lines, "
        "coalesce((select sum(p.amount) from payments p where p.order_id = o.id and p.status = '승인'), 0) as paid "
        "from orders o order by o.id desc limit %s",
        (limit,),
    ).fetchall()


def screens(conn: psycopg.Connection, limit: int = 50) -> list[dict]:
    """손님에게 보인 화면의 기록을 최근 것부터."""
    return conn.execute(
        "select id, at, table_no, order_id, spec ->> 'screen' as screen, spec, passed from screen_log order by id desc limit %s",
        (limit,),
    ).fetchall()


# 명령


def main(argv: list[str]) -> int:
    command = argv[0] if argv else ""
    if command not in ("setup", "menu", "audit", "scores"):
        print(__doc__)
        return 2
    try:
        conn = connect()
    except psycopg.OperationalError as error:
        print("데이터베이스에 연결하지 못했습니다. 먼저 'docker compose up -d'로 켭니다.")
        print(f"  까닭: {str(error).strip().splitlines()[0]}")
        return 1
    with conn:
        if command == "setup":
            setup(conn)
            save_menu(conn, Menu.from_file())
            print(f"표를 만들고 메뉴 {len(load_menu(conn))}개를 넣었습니다.")
            return 0
        try:
            menu = load_menu(conn)
        except (psycopg.errors.UndefinedTable, MenuError):
            print("표나 메뉴판이 아직 없습니다. 먼저 'uv run -m core.db setup'을 돌립니다.")
            return 1
        if command == "scores":
            try:
                found = scores(conn)
            except psycopg.errors.UndefinedTable:
                found = []
            for row in found:
                verdict = {True: "합격", False: "불합격", None: "-"}[row["passed"]]
                print(f"{row['id']:>4}  {row['at'].astimezone():%Y-%m-%d %H:%M}  {row['set_name']:<8}  {row['done']}/{row['total']}  {verdict}  {row['maker']}")
            if not found:
                print("적힌 점수가 없습니다. 'uv run evals/score.py --db'로 채점하면 남습니다.")
            return 0
        if command == "menu":
            for item in menu.items():
                mark = " (품절)" if item.sold_out else ""
                spicy = menu.spicy_labels[item.spicy]["ko"]
                print(f"{item.id}  {item.name_ko}{mark}  {won(item.price)}  {spicy}  {', '.join(item.allergens) or '-'}")
        else:
            problems = audit(conn)
            print("\n".join(problems) if problems else "적힌 주문의 돈이 모두 맞습니다.")
            return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
