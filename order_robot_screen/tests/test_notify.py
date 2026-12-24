"""알림. n8n으로 보내고, 닿지 못하면 알림함에 바로 넣는다."""

import threading
import urllib.error

import pytest

from core.notify import KINDS, Notifier, webhook


def test_without_an_address_the_alert_goes_straight_to_the_inbox():
    inbox = []
    notifier = Notifier(url="", inbox=inbox.append)
    note = notifier.send("staff_call", 3, "손님이 화면에서 부름")
    assert inbox == [note] and notifier.recent == [note]
    assert (note["kind"], note["title"], note["table"], note["text"], note["via"], note["error"]) == (
        "staff_call", "직원 호출", 3, "손님이 화면에서 부름", "direct", None)


def test_with_an_address_it_posts_to_n8n_and_leaves_the_inbox_alone():
    posted, inbox = [], []
    notifier = Notifier(url="http://n8n.test/webhook/x", inbox=inbox.append, background=False,
                        post=lambda url, body, wait: posted.append((url, body, wait)))
    note = notifier.send("paid", 2, "9,000원 카드", amount=9000, method="card")
    assert note["via"] == "n8n" and inbox == []
    url, body, wait = posted[0]
    assert url == "http://n8n.test/webhook/x" and wait == notifier.wait
    assert body == {"at": note["at"], "kind": "paid", "title": "결제 완료", "table": 2, "text": "9,000원 카드",
                    "facts": {"amount": 9000, "method": "card"}}  # 이 밖의 것은 보내지 않는다


@pytest.mark.parametrize("error", [urllib.error.URLError("refused"), TimeoutError(), ConnectionResetError()])
def test_when_n8n_cannot_be_reached_the_alert_is_not_lost(error):
    def post(url, body, wait):
        raise error

    inbox = []
    notifier = Notifier(url="http://n8n.test/webhook/x", inbox=inbox.append, post=post, background=False)
    note = notifier.send("staff_call", 1, "부름")
    assert inbox == [note] and note["via"] == "direct" and note["error"] == type(error).__name__


def test_sending_does_not_wait_for_n8n():
    gate, inbox = threading.Event(), []
    notifier = Notifier(url="http://n8n.test/webhook/x", inbox=inbox.append, post=lambda *a: gate.wait(5))
    note = notifier.send("staff_call", 1, "부름")
    assert note["via"] == "sending"  # 아직 보내는 중인데 이미 돌아왔다
    gate.set()
    notifier.wait_all()
    assert note["via"] == "n8n" and inbox == []


def test_a_broken_inbox_does_not_break_the_sender():
    def inbox(note):
        raise RuntimeError("데이터베이스가 꺼짐")

    note = Notifier(url="", inbox=inbox).send("staff_call", 1, "부름")
    assert "RuntimeError" in note["error"]
    assert Notifier(url="").send("staff_call", 1)["via"] == "direct"  # 알림함이 없어도 된다


def test_unknown_kinds_are_refused_and_only_the_latest_are_kept():
    notifier = Notifier(url="")
    with pytest.raises(ValueError):
        notifier.send("gossip", 1, "…")
    for i in range(230):
        notifier.send("staff_call", 1, str(i))
    assert len(notifier.recent) == 200 and notifier.recent[-1]["text"] == "229"
    assert set(KINDS) >= {"staff_call", "paid", "pay_failed", "stuck", "menu_changed", "screen_check", "unheard"}


def test_the_address_comes_from_the_environment(monkeypatch):
    monkeypatch.delenv("ORDER_ROBOT_WEBHOOK", raising=False)
    assert webhook() == "" and Notifier().url == ""
    monkeypatch.setenv("ORDER_ROBOT_WEBHOOK", " http://127.0.0.1:5680/webhook/order-robot ")
    assert Notifier().url == "http://127.0.0.1:5680/webhook/order-robot"
