"""홀. 로봇, 테이블, 화면 제작, 알림이 이어져 한 바퀴를 돈다."""

import threading

import pytest

from core.checker import check_spec
from core.floor import IDLE_LIMIT, LINGER, PATIENCE, STOP, TO_MENU, Floor
from core.menu import Menu
from core.notify import Notifier
from core.order import CANCELLED, PAID
from core.pay import DECLINED, VirtualPay
from core.robot import IDLE, MOVING, SERVING
from core.table import Dropped

SOUPS = {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M012"}, {"part": "menu_card", "menu_id": "M013"}]}


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def go(self, seconds: float) -> None:
        self.now += seconds


class Slow:
    """문이 열릴 때까지 답하지 않는 화면 제작. 답은 된장찌개를 담고 국물 메뉴를 보여 주는 것."""

    def __init__(self):
        self.gate, self.ended = threading.Event(), threading.Event()
        self.error = None

    def __call__(self, tools, text):
        try:
            if text == "글자 크게":  # 아는 말처럼 바로 답한다
                tools.set_style(text_scale=1.3)
                return {"route": "known", "did": ["set_style"]}
            self.gate.wait(5)
            tools.add_item("M012")
            tools.show(SOUPS)
            return {"route": "new", "did": ["add_item", "show"]}
        except Exception as error:
            self.error = error
            raise
        finally:
            self.ended.set()


@pytest.fixture
def menu():
    return Menu.from_file()


def open_floor(menu, **options):
    clock, inbox = Clock(), []
    floor = Floor(menu, notifier=Notifier(url="", inbox=inbox.append), clock=clock, quick=0.05, **options)
    return floor, clock, inbox


def seat(floor, clock, table=2):
    floor.call(table)
    floor.tick()
    clock.go(floor.robot.travel + 0.1)
    floor.tick()
    assert floor.at == table


def order_and_confirm(floor, menu_id="M012"):
    floor.touch(f"open:{menu_id}")
    floor.touch(f"add:{menu_id}")
    floor.touch("cart")
    while floor.screen().target("confirm") is None:
        floor.touch(f"page:{floor.screen().page + 1}")
    floor.touch("confirm")


def kinds(inbox):
    return [note["kind"] for note in inbox]


# 한 바퀴


def test_the_face_shows_while_resting_and_moving_and_the_menu_on_arrival(menu):
    floor, clock, _ = open_floor(menu)
    assert floor.screen().kind == "face" and floor.state()["robot"]["status"] == IDLE and floor.table is None
    assert floor.call(2) == 1
    floor.tick()
    moving = floor.screen()
    assert moving.kind == "face" and any("2번 테이블" in text.text for text in moving.texts)
    assert floor.state()["robot"]["status"] == MOVING and floor.at is None
    clock.go(4.1)
    state = floor.tick()
    assert state["robot"]["status"] == SERVING and state["at"] == 2 and state["quiet"] == 0.0
    assert floor.screen().kind == "menu_list" and floor.table.order.table == 2


def test_every_screen_off_the_table_passes_the_checker_and_keeps_the_staff_button(menu):
    floor, clock, _ = open_floor(menu, maker=Slow())
    looks = [floor.screen()]
    floor.call(1)
    floor.tick()
    looks.append(floor.screen())
    clock.go(5)
    floor.tick()
    floor.touch("open:M010")
    floor.touch("add:M010")
    floor.say("국물 있는 거 뭐 있어요?")
    looks.append(floor.screen())
    for look in looks:
        order = floor.table.order if look.kind == "ask" else None
        assert check_spec(look.spec, menu, order)["pass"]
        assert look.target("staff") is not None
    floor.maker.gate.set()
    floor.maker.ended.wait(5)


def test_touch_speech_and_payment_go_through_to_the_receipt_and_the_robot_moves_on(menu):
    saved = []
    floor, clock, inbox = open_floor(menu, on_done=saved.append)
    seat(floor, clock)
    floor.call(3)
    order_and_confirm(floor)
    order = floor.table.order
    assert floor.screen().kind == "pay_methods" and floor.present() is None  # 아직 결제를 기다리는 화면이 아니다
    floor.touch("pay:card")
    turn = floor.present()
    assert turn["screen"] == "receipt" and order.status == PAID and saved == [order]
    assert kinds(inbox) == ["paid"] and inbox[0]["table"] == 2
    assert inbox[0]["text"] == "9,000원 카드, 모두 받음" and inbox[0]["facts"] == {"amount": 9000, "method": "card", "remaining": 0}
    clock.go(LINGER - 1)
    floor.tick()
    assert floor.at == 2  # 영수증을 잠깐 보여 준다
    clock.go(2)
    floor.tick()
    assert floor.at is None and floor.screen().kind == "face" and floor.robot.served == 1
    floor.tick()
    assert floor.robot.status == MOVING and floor.robot.table == 3  # 기다리던 테이블로 간다


def test_a_declined_payment_is_told_and_can_be_tried_again(menu):
    floor, clock, inbox = open_floor(menu, gateway=VirtualPay([DECLINED]))
    seat(floor, clock)
    order_and_confirm(floor)
    floor.touch("pay:card")
    assert floor.present()["screen"] == "pay_methods"
    assert kinds(inbox) == ["pay_failed"] and "9,000원 카드" in inbox[0]["text"]
    floor.touch("pay:mobile")
    floor.present()
    assert kinds(inbox) == ["pay_failed", "paid"] and floor.table.order.status == PAID


def test_a_staff_call_is_sent_once(menu):
    floor, clock, inbox = open_floor(menu)
    seat(floor, clock)
    floor.touch("staff")
    floor.touch("home")
    floor.touch("staff")
    assert kinds(inbox) == ["staff_call", "staff_call"] and inbox[0]["table"] == 2
    assert [event["kind"] for event in floor.events].count("staff_call") == 2


def test_nothing_happens_without_a_table_or_for_a_button_that_is_not_there(menu):
    floor, clock, _ = open_floor(menu)
    assert floor.touch("staff") is None and floor.say("비빔밥 하나 주세요") is None and floor.present() is None
    assert floor.leave() is False
    seat(floor, clock)
    assert floor.touch("confirm") is None and floor.say("   ") is None
    with pytest.raises(KeyError):
        floor.call(9)


# 조용한 손님


def test_a_quiet_table_is_asked_once_and_then_left(menu):
    floor, clock, _ = open_floor(menu)
    seat(floor, clock)
    clock.go(IDLE_LIMIT - 1)
    floor.tick()
    assert floor.screen().kind == "menu_list"
    clock.go(2)
    state = floor.tick()
    assert floor.screen().kind == "ask" and state["nudged"] and len(floor.screen().targets) >= 2
    clock.go(IDLE_LIMIT + 1)
    floor.tick()
    assert floor.at is None and floor.robot.status == IDLE and floor.tables[2].order is None
    assert floor.tables[2].done[-1].status == CANCELLED


def test_answering_the_question_keeps_the_robot_and_starts_the_wait_over(menu):
    floor, clock, _ = open_floor(menu)
    seat(floor, clock)
    floor.touch("open:M010")
    floor.touch("add:M010")
    clock.go(IDLE_LIMIT + 1)
    floor.tick()
    assert [text.text for text in floor.screen().texts if text.text in ("더 볼게요", "이대로 주문할게요", "주문 안 할게요")] == [
        "더 볼게요", "이대로 주문할게요", "주문 안 할게요"]
    floor.touch("answer:1")
    assert floor.screen().kind == "cart" and not floor.state()["nudged"]
    clock.go(IDLE_LIMIT - 1)
    floor.tick()
    assert floor.at == 2 and floor.screen().kind == "cart"


def test_a_table_that_has_paid_part_cannot_be_left_and_staff_are_told(menu):
    floor, clock, inbox = open_floor(menu)
    seat(floor, clock)
    order_and_confirm(floor, "M013")
    floor.touch("split:2")
    floor.touch("pay:card")
    floor.present()
    assert floor.table.order.paid() == 7000
    clock.go(IDLE_LIMIT + 1)
    floor.tick()
    clock.go(IDLE_LIMIT + 1)
    floor.tick()
    assert floor.at == 2 and floor.robot.status == SERVING and floor.table.order.paid() == 7000
    assert kinds(inbox) == ["paid", "stuck"] and floor.leave() is False


# 새 말을 기다리는 동안


def test_a_known_saying_answers_at_once(menu):
    floor, clock, _ = open_floor(menu, maker=Slow())
    seat(floor, clock)
    turn = floor.say("글자 크게")
    assert turn["maker"]["route"] == "known" and not floor.busy and floor.table.style == {"text_scale": 1.3}


def test_a_new_saying_shows_the_waiting_screen_until_the_answer_comes(menu):
    floor, clock, _ = open_floor(menu, maker=Slow())
    seat(floor, clock)
    assert floor.say("국물 있는 거 뭐 있어요?") is None and floor.busy
    waiting = floor.screen()
    assert waiting.kind == "ask" and waiting.target(STOP) is not None and waiting.target(TO_MENU) is not None
    assert any("찾고 있어요" in text.text for text in waiting.texts)
    clock.go(7)
    state = floor.tick()
    assert state["busy"] == 7.0 and state["asked"] == "국물 있는 거 뭐 있어요?" and state["quiet"] is None
    floor.maker.gate.set()
    floor.maker.ended.wait(5)
    floor._job["thread"].join(5)
    floor.tick()
    assert not floor.busy and floor.screen().kind == "menu_list"
    assert [line.menu_id for line in floor.table.order.lines] == ["M012"] and floor.unheard == []
    assert floor.state()["quiet"] == 0.0  # 답이 온 때부터 다시 센다


def test_stopping_the_wait_keeps_a_late_answer_away_from_the_order_and_the_screen(menu):
    floor, clock, _ = open_floor(menu, maker=Slow())
    seat(floor, clock)
    floor.touch("open:M010")
    floor.touch("add:M010")
    floor.say("국물 있는 거 뭐 있어요?")
    turn = floor.touch(STOP)
    assert turn["reply"] == "dropped" and not floor.busy and floor.screen().kind == "menu_list"
    shown = len(floor.table.shown)
    floor.maker.gate.set()
    floor.maker.ended.wait(5)
    assert isinstance(floor.maker.error, Dropped)  # 늦게 온 답은 첫 도구에서 멈췄다
    assert [(line.menu_id, line.qty) for line in floor.table.order.lines] == [("M010", 1)]
    assert len(floor.table.shown) == shown and floor.screen().kind == "menu_list"
    assert floor.unheard == [{"text": "국물 있는 거 뭐 있어요?", "why": "손님이 그만 찾게 함"}]


def test_touching_anything_else_while_waiting_stops_the_wait_and_does_that(menu):
    floor, clock, inbox = open_floor(menu, maker=Slow())
    seat(floor, clock)
    floor.say("국물 있는 거 뭐 있어요?")
    floor.touch("staff")
    assert not floor.busy and kinds(inbox) == ["staff_call"]
    floor.say("국물 있는 거 뭐 있어요?")
    assert floor.touch(TO_MENU)["screen"] == "menu_list" and not floor.busy
    floor.maker.gate.set()


def test_an_answer_that_takes_too_long_is_given_up_by_the_floor(menu):
    floor, clock, _ = open_floor(menu, maker=Slow())
    seat(floor, clock)
    floor.say("국물 있는 거 뭐 있어요?")
    clock.go(PATIENCE - 1)
    floor.tick()
    assert floor.busy
    clock.go(2)
    floor.tick()
    assert not floor.busy and floor.unheard[-1]["why"] == "AI의 답이 너무 늦음" and floor.at == 2
    floor.maker.gate.set()
    floor.maker.ended.wait(5)
    assert floor.table.order.lines == ()


def test_a_maker_that_breaks_leaves_the_basic_screen_and_the_saying_is_noted(menu):
    def broken(tools, text):
        raise RuntimeError("AI가 끊김")

    floor, clock, _ = open_floor(menu, maker=broken)
    seat(floor, clock)
    turn = floor.say("아무 말")
    assert turn["reply"] == "ask" and floor.screen().kind == "ask" and floor.unheard[0]["text"] == "아무 말"


# 메뉴판과 기록


def test_a_new_menu_waits_for_the_guest_to_finish(menu):
    floor, clock, _ = open_floor(menu)
    seat(floor, clock)
    changed = Menu(menu.to_dict())
    changed.set_price("M012", 9500)
    assert floor.set_menu(changed) is False and floor.table.menu.get("M012").price == 9000
    order_and_confirm(floor)
    assert floor.table.order.total() == 9000  # 이 손님은 보던 값 그대로 낸다
    floor.touch("pay:card")
    floor.present()
    clock.go(LINGER + 1)
    floor.tick()
    assert floor.menu is changed and all(table.menu is changed for table in floor.tables.values())
    assert Floor(menu).set_menu(changed) is True  # 손님이 없으면 바로 바뀐다


def test_shown_screens_and_finished_orders_are_handed_to_the_recorders_even_when_they_fail(menu):
    shown = []

    def on_done(order):
        raise RuntimeError("데이터베이스가 꺼짐")

    floor, clock, _ = open_floor(menu, on_done=on_done, on_shown=lambda table, look: shown.append((table, look["screen"])))
    seat(floor, clock)
    order_and_confirm(floor)
    floor.touch("pay:card")
    floor.present()
    assert shown[0] == (2, "menu_list") and shown[-1] == (2, "receipt")
    assert len(shown) == len(floor.table.shown) - 1  # 테이블을 만들 때의 얼굴 화면은 손님이 오기 전이다
    assert any(event["kind"] == "not_saved" for event in floor.events)


def test_an_order_left_empty_is_not_recorded(menu):
    saved = []
    floor, clock, _ = open_floor(menu, on_done=saved.append)
    seat(floor, clock)
    assert floor.leave() is True and saved == []
    seat(floor, clock, 1)
    floor.touch("open:M010")
    floor.touch("add:M010")
    floor.leave()
    assert [order.status for order in saved] == [CANCELLED]
