"""한 테이블의 주문 한 바퀴를 AI 없이 돌려 본다.

    uv run demo.py

메뉴판에서 찾기 -> 담기 -> 고치기 -> 화면에서 확인 -> 결제(거절 뒤 다시) -> 기록.
데이터베이스가 꺼져 있으면 마지막의 기록만 건너뛴다.
"""

from core.menu import Menu
from core.money import won
from core.order import TOUCH, VOICE, Order, OrderError
from core.pay import DECLINED, METHODS, VirtualPay


def show(order: Order) -> None:
    for line in order.lines:
        item = order.menu.get(line.menu_id)
        extra = f" ({', '.join(order.option_text(line))})" if order.option_text(line) else ""
        print(f"    {item.name_ko}{extra} x{line.qty}   {won(order.line_total(line))}")
    print(f"    합계 {won(order.total())}   [{order.status}]")


def main() -> None:
    menu = Menu.from_file()
    print(f"메뉴판: {len(menu)}개. {menu.note}\n")

    print('1. "안 매운 거 뭐 있어요?"  ->  메뉴판에서 찾는다')
    for item in menu.find(max_spicy=0, category="stew") + menu.find(max_spicy=0, category="rice"):
        print(f"    {item.id} {item.name_ko}  {won(item.price)}  알레르기: {', '.join(item.allergens)}")

    print("\n2. 담는다")
    order = Order(menu, table=3)
    order.add_item("M012")
    stew = order.add_item("M010", qty=2)
    show(order)

    print("\n3. 고친다: 김치찌개를 덜 맵게, 공깃밥 추가")
    order.set_option(stew.line_id, "G01", "mild")
    order.set_option(stew.line_id, "G03", "rice")
    show(order)

    print("\n4. 품절인 메뉴와 터무니없는 개수는 담기지 않는다")
    for menu_id, qty in (("M001", 1), ("M012", 100)):
        try:
            order.add_item(menu_id, qty=qty)
        except OrderError as error:
            print(f"    거절: {error}")

    print("\n5. 결제로 넘어가려면 화면을 눌러 확인해야 한다")
    try:
        order.confirm(VOICE)
    except OrderError as error:
        print(f'    "결제할게요"라는 말만으로는: {error}')
    print(f"    화면의 확인을 누르면: {won(order.confirm(TOUCH))} 확인됨")

    print("\n6. 둘이 나눠 낸다. 첫 카드는 거절되고, 다른 방법으로 다시 낸다")
    gateway = VirtualPay([DECLINED])
    print(f"    한 사람 몫: {', '.join(won(share) for share in order.start_pay(parts=2))}")
    for method in ("card", "mobile", "card"):
        result = order.pay(gateway, method)
        number = f"(번호 {result.approval_no})" if result.ok else ""
        print(f"    {METHODS[method]['ko']} {won(result.amount)}: {result.status}{number}   남은 돈 {won(order.remaining())}")
    show(order)
    print(f"    돈 점검: {order.audit() or '맞음'}")

    print("\n7. 데이터베이스에 적는다")
    try:
        import psycopg

        from core import db

        with db.connect() as conn:
            db.setup(conn)
            order_id = db.save_order(conn, order)
            saved = db.read_order(conn, order_id)
            print(f"    주문 {order_id}번: {saved['status']}, {won(saved['total'])}, 결제 시도 {len(saved['payments'])}번")
            print(f"    적힌 주문의 돈 점검: {db.audit(conn) or '맞음'}")
    except psycopg.OperationalError:
        print("    건너뜀: 데이터베이스가 꺼져 있음. 'docker compose up -d'로 켠다")


if __name__ == "__main__":
    main()
