"""데이터베이스 시험. PostgreSQL이 켜져 있어야 돈다(docker compose up -d).

시험은 그때마다 따로 만든 방(schema) 안에서만 일하고 끝나면 그 방을 지운다.
개발용으로 넣어 둔 메뉴판과 주문 기록은 건드리지 않는다.
"""

import uuid

import psycopg
import pytest

from core import db
from core.checker import check_spec
from core.menu import Menu, MenuError
from core.order import TOUCH, Order
from core.pay import APPROVED, DECLINED, VirtualPay


@pytest.fixture(scope="module")
def room():
    name = f"test_{uuid.uuid4().hex[:10]}"
    try:
        conn = db.connect(schema=name)
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL에 연결할 수 없음. 'docker compose up -d' 뒤에 다시 돌린다")
    db.setup(conn)
    yield conn
    conn.execute(f'drop schema "{name}" cascade')
    conn.close()


@pytest.fixture
def conn(room):
    """시험마다 처음 메뉴판으로 되돌린다."""
    db.save_menu(room, Menu.from_file())
    return room


def paid_order(conn, gateway=None):
    """된장찌개 1, 김치찌개(덜 맵게, 공깃밥) 2를 담아 결제까지 끝낸 주문. 합계 29,000원."""
    order = Order(db.load_menu(conn), table=3)
    order.add_item("M012")
    order.add_item("M010", qty=2, options={"G01": "mild", "G03": "rice"})
    order.confirm(TOUCH)
    order.start_pay()
    gateway = gateway or VirtualPay()
    while order.status == "결제 중":
        order.pay(gateway, "card")
    db.save_order(conn, order)
    return order


# 메뉴판


def test_setup_can_run_again(conn):
    db.setup(conn)
    assert len(db.load_menu(conn)) == 23


def test_menu_comes_back_the_same(conn):
    assert db.load_menu(conn) == Menu.from_file()


def test_saving_the_menu_again_replaces_it(conn):
    menu = Menu.from_file()
    menu.set_price("M012", 9500)
    db.save_menu(conn, menu)
    assert db.load_menu(conn) == menu


def test_owner_changes_reach_the_next_order(conn):
    db.set_price(conn, "M012", 9500)
    db.set_sold_out(conn, "M007")
    menu = db.load_menu(conn)
    assert menu.get("M012").price == 9500 and menu.get("M007").sold_out
    with pytest.raises(MenuError):
        db.set_price(conn, "M999", 1000)
    with pytest.raises(MenuError):
        db.set_price(conn, "M012", -1)


def test_database_itself_refuses_bad_menu_rows(conn):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute("insert into menu_allergens values ('M012', '계란')")  # 목록에 없는 알레르기 이름
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("update menu_items set price = -1 where id = 'M012'")
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("update menu_items set spicy = 4 where id = 'M012'")


# 주문과 결제


def test_order_is_written_with_names_and_prices(conn):
    order = paid_order(conn)
    saved = db.read_order(conn, order.id)
    assert (saved["table_no"], saved["status"], saved["total"]) == (3, "결제 끝", 29000)
    assert [(l["name_ko"], l["qty"], l["unit_price"], l["options"], l["option_text"]) for l in saved["lines"]] == [
        ("된장찌개", 1, 9000, {"G03": []}, []),
        ("김치찌개", 2, 10000, {"G01": "mild", "G03": ["rice"]}, ["덜 맵게", "공깃밥"]),
    ]
    assert [(p["amount"], p["method"], p["status"], p["approval_no"]) for p in saved["payments"]] == [
        (29000, "card", APPROVED, "V000001")
    ]
    assert db.audit(conn) == []


def test_saving_step_by_step_does_not_repeat_anything(conn):
    order = Order(db.load_menu(conn), table=5)
    order.add_item("M012")
    first_id = db.save_order(conn, order)
    assert db.read_order(conn, first_id)["status"] == "주문 중"

    order.add_item("M021")
    order.confirm(TOUCH)
    order.start_pay(parts=2)
    gateway = VirtualPay([DECLINED])
    order.pay(gateway, "card")
    db.save_order(conn, order)
    order.pay(gateway, "card")
    order.pay(gateway, "mobile")
    db.save_order(conn, order)
    db.save_order(conn, order)  # 한 번 더 적어도

    saved = db.read_order(conn, order.id)
    assert order.id == first_id
    assert (saved["status"], saved["total"], len(saved["lines"])) == ("결제 끝", 17000, 2)
    assert [(p["share"], p["amount"], p["status"]) for p in saved["payments"]] == [
        (0, 8500, DECLINED), (0, 8500, APPROVED), (1, 8500, APPROVED)
    ]
    assert db.audit(conn) == []


def test_record_keeps_the_price_of_that_day(conn):
    order = paid_order(conn)
    db.set_price(conn, "M012", 12000)
    assert db.read_order(conn, order.id)["lines"][0]["unit_price"] == 9000
    assert db.audit(conn) == []


def test_audit_catches_a_changed_total(conn):
    order = paid_order(conn)
    conn.execute("update orders set total = total - 1000 where id = %s", [order.id])
    problems = db.audit(conn)
    assert len(problems) == 2 and all(f"주문 {order.id}" in p for p in problems)
    conn.execute("update orders set total = total + 1000 where id = %s", [order.id])
    assert db.audit(conn) == []


def test_database_itself_refuses_bad_money_rows(conn):
    order = paid_order(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("update orders set status = '외상' where id = %s", [order.id])
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("update order_lines set qty = 0 where order_id = %s", [order.id])
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("update payments set amount = 0 where order_id = %s", [order.id])


def test_a_failed_save_leaves_nothing_half_written(conn):
    order = Order(db.load_menu(conn), table=2)
    order.add_item("M012")
    db.save_order(conn, order)
    order.add_item("M021")
    order.table = None  # 테이블 번호가 없으면 적을 수 없다
    with pytest.raises(psycopg.errors.NotNullViolation):
        db.save_order(conn, order)
    saved = db.read_order(conn, order.id)
    assert (saved["table_no"], saved["total"], len(saved["lines"])) == (2, 9000, 1)


def test_missing_order(conn):
    with pytest.raises(LookupError):
        db.read_order(conn, 987654321)


# 화면 기록


def test_screen_log(conn):
    spec = {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M012"}]}
    fails = [{"id": "C1", "got": "글자 높이 9mm", "need": "12mm 이상"}]
    log_id = db.log_screen(conn, table=3, spec=spec, passed=False, fails=fails)
    row = conn.execute("select * from screen_log where id = %s", [log_id]).fetchone()
    assert (row["table_no"], row["spec"], row["passed"], row["fails"], row["order_id"]) == (3, spec, False, fails, None)


def test_screen_log_takes_the_checkers_result_as_it_is(conn):
    """검사기가 돌려준 결과를 고치지 않고 그대로 적는다. 통과한 화면도, 떨어진 화면도."""
    menu = db.load_menu(conn)
    order = Order(menu, table=3)
    order.add_item("M012")
    good = {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M012"}]}
    bad = {"screen": "menu_list", "style": {"text_scale": 1.5},
           "parts": [{"part": "compare", "menu_ids": ["M004", "M010", "M012"]}]}
    for spec, passes in ((good, True), (bad, False)):
        result = check_spec(spec, menu, order)
        assert result["pass"] is passes
        log_id = db.log_screen(conn, table=3, spec=spec, passed=result["pass"], fails=result["fails"])
        row = conn.execute("select * from screen_log where id = %s", [log_id]).fetchone()
        assert (row["spec"], row["passed"], row["fails"]) == (spec, passes, result["fails"])


# 채점 점수


def test_score_is_written_and_read_back(conn):
    from evals.score import load, score

    menu = db.load_menu(conn)
    result = score(load("practice"), menu)
    first = db.log_score(conn, result)
    exam = score({**load("exam"), "problems": load("exam")["problems"][14:15]}, menu)  # 터치만 쓰는 문제 하나
    second = db.log_score(conn, exam)
    newest, older = db.scores(conn)[:2]
    assert (newest["id"], older["id"]) == (second, first)
    assert (older["set_name"], older["maker"], older["total"], older["done"], older["passed"]) == ("practice", "화면 제작 없음", 30, 4, None)
    assert [row["id"] for row in older["rows"]] == [f"P{n:02d}" for n in range(1, 31)]
    assert older["rows"][0]["why"] and older["gates"] == result["gates"]
    assert newest["passed"] is False and newest["done"] == newest["total"] == 1  # 한 문제는 맞아도 24개 관문에는 못 미친다
    assert [row["id"] for row in db.scores(conn, "exam")] == [second]
    with pytest.raises(psycopg.errors.CheckViolation):
        db.log_score(conn, {**result, "done": 31})


# 알림함과 기록 보기


def test_alerts_are_kept_newest_first_with_where_they_came_from(conn):
    conn.execute("delete from alert_log")
    first = db.add_alert(conn, {"kind": "staff_call", "table": 3, "text": "손님이 화면에서 부름", "facts": {}, "via": "direct"})
    second = db.add_alert(conn, {"kind": "screen_check", "table": None, "text": "탈락 0가지", "facts": {"passed": True}}, "n8n")
    rows = db.alerts(conn)
    assert [row["id"] for row in rows] == [second, first]
    assert (rows[0]["kind"], rows[0]["table_no"], rows[0]["facts"], rows[0]["via"]) == ("screen_check", None, {"passed": True}, "n8n")
    assert (rows[1]["table_no"], rows[1]["text"], rows[1]["via"]) == (3, "손님이 화면에서 부름", "direct")
    assert db.alerts(conn, limit=1) == rows[:1]


def test_finished_orders_and_shown_screens_can_be_listed(conn):
    order = paid_order(conn)
    db.save_order(conn, order)
    db.log_screen(conn, 3, {"screen": "receipt", "say": "고맙습니다."}, True, [], order.id)
    row = next(row for row in db.orders(conn) if row["id"] == order.id)
    assert (row["table_no"], row["status"], row["total"], row["paid"]) == (3, "결제 끝", 29000, 29000)
    assert row["lines"].startswith("된장찌개 1, 김치찌개 2")
    look = db.screens(conn)[0]
    assert (look["screen"], look["table_no"], look["order_id"], look["passed"]) == ("receipt", 3, order.id, True)
