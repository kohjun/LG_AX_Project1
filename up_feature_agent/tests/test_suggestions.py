"""제안 장부 시험. 꺼낸 제안과 고객의 답이 남는지, 기다리는 제안이 둘이 되지 않는지 본다.

뒤쪽 시험(test_real_database_*)은 UP_TEST_DATABASE_URL을 준 때만 돈다. 시험마다 다른 가전 이름을 쓰고, 넣은 줄은 끝에 지운다.
"""

import json
import os
import uuid
from datetime import datetime, timedelta

import psycopg
import pytest

from store.journal import SCHEMA, Journal
from store.suggestions import ADD, READ, Book, Kept, Taken, connected
from store.usage import Unread
from watch.signals import BY_HAND, LATE, Signal
from watch.suggest import DECLINED, FAILED, TAKEN, WAITING, pick, raised

NOW = datetime(2027, 1, 20, 12)
SEEN = (datetime(2027, 1, 12, 6, 35), datetime(2027, 1, 19, 6, 35, 30))
LATE_ONE = Signal(LATE, "night", 1, SEEN, {"by": "06:30", "opened": ["06:35"] * 3, "ends": "07:08", "since": "2027-01-12", "times": 8, "of": 8})
HAND_ONE = Signal(BY_HAND, "night", 1, SEEN, {"what": "spin", "to": 800.0, "set": [800], "was": [400, 1200], "since": "2027-01-12", "times": 8, "of": 8})
real = pytest.mark.skipif(not os.environ.get("UP_TEST_DATABASE_URL"), reason="UP_TEST_DATABASE_URL을 준 때만 진짜 PostgreSQL로 본다")


def lifetime(book) -> None:
    """제안 하나가 꺼내져서 닫히기까지. 어느 장부든 같아야 한다."""
    assert book.read() == []
    first = book.add(raised(LATE_ONE, NOW, "6시 반까지 끝나게 고칠까요?", new=2))
    assert first.id is not None and book.read() == [first]  # 근거가 된 때와 고치자는 내용까지 그대로 돌아온다
    with pytest.raises(Taken):  # 고객 앞에는 하나만 둔다
        book.add(raised(HAND_ONE, NOW, "800으로 고칠까요?"))
    failed = book.add(raised(HAND_ONE, NOW, state=FAILED))  # 닫힌 채로 적는 것은 기다리는 것이 아니다
    assert pick([LATE_ONE, HAND_ONE], book.read(), NOW + timedelta(days=1)) is None
    assert book.close(first.id, DECLINED, NOW + timedelta(days=1)) is True
    assert book.close(first.id, TAKEN, NOW + timedelta(days=2)) is False  # 이미 답한 것은 바꾸지 않는다
    after = book.read()
    assert [(one.id, one.state, one.closed) for one in after] == [(first.id, DECLINED, NOW + timedelta(days=1)), (failed.id, FAILED, NOW)]
    assert pick([LATE_ONE, HAND_ONE], after, NOW + timedelta(days=5)) is None  # 거절한 지 나흘, 못 만든 지 닷새
    assert pick([LATE_ONE, HAND_ONE], after, NOW + timedelta(days=8)) is HAND_ONE
    assert pick([LATE_ONE], after, NOW + timedelta(days=31)) is LATE_ONE
    again = book.add(raised(LATE_ONE, NOW + timedelta(days=31), "다시 여쭤요."))
    assert again.state == WAITING and len(book.read()) == 3
    assert book.close(again.id, TAKEN, NOW + timedelta(days=32), 4) is True  # 대답을 듣고 그 자리에서 만든 버전을 함께 적는다
    assert [(one.state, one.new, one.request) for one in book.read()] == [(DECLINED, 2, None), (FAILED, None, None), (TAKEN, 4, None)]


def test_ledger_kept_in_memory():
    lifetime(Kept())


def test_ledger_is_in_memory_in_tests_and_without_a_database():
    assert isinstance(connected(os.getcwd()), Kept)


def test_unreachable_database_is_not_read_as_an_empty_ledger():
    book = Book("postgresql://up:x@127.0.0.1:1/up")
    with pytest.raises(Unread):  # 빈 장부로 여기면 거절한 제안을 또 꺼낸다
        book.read()
    with pytest.raises(Unread):  # 적지 못한 제안을 고객에게 보이면 답을 적을 곳이 없다
        book.add(raised(LATE_ONE, NOW))


# 진짜 PostgreSQL


@pytest.fixture
def database():
    url = os.environ["UP_TEST_DATABASE_URL"]
    names = [f"test-{uuid.uuid4().hex[:12]}", f"test-{uuid.uuid4().hex[:12]}"]
    with psycopg.connect(url, autocommit=True) as link:
        link.execute(SCHEMA.read_text(encoding="utf-8"))
    yield url, names
    with psycopg.connect(url, autocommit=True) as link:
        link.execute("DELETE FROM suggestions WHERE appliance = ANY(%s)", (names,))


@real
def test_real_database_ledger(database):
    url, (mine, other) = database
    book = Book(url, mine)
    lifetime(book)
    assert Book(url, other).read() == []  # 가전마다 따로다
    waiting = Book(url, other).add(raised(HAND_ONE, NOW, "800으로 고칠까요?"))  # 다른 가전에는 따로 꺼낼 수 있다
    assert waiting.state == WAITING and len(Book(url, mine).read()) == 3
    book.shut()


@real
def test_real_database_remembers_which_version_a_feature_improves(database):
    """기록이 쓰는 문장 그대로를 진짜 표에 넣어 본다. 요청이 생기면 n8n이 사람에게 알리므로, 되돌릴 트랜잭션 안에서만 넣는다."""
    url, _ = database
    said, request = [], str(uuid.uuid4())
    journal = Journal(url)
    journal._write = lambda sql, values: said.append((sql, values)) or True  # 적으려던 문장만 받아 둔다
    journal.open("쓰는 모습을 보고 고치기", source="사용 기록")
    made, opened = said.pop()
    journal.pack(request, "night", 1, "밤 탈수", "def feature(washer):\n    pass\n", [])
    journal.pack(request, "night", 2, "밤 탈수", "def feature(washer):\n    pass\n", [], improves=1)
    mine = f"test-{uuid.uuid4().hex[:12]}"
    asked = raised(LATE_ONE, NOW, "고칠까요?", new=2)
    with psycopg.connect(url) as link:
        link.execute(made, (request, *opened[1:]))  # 기록이 요청을 여는 문장 그대로. 번호만 이 시험의 것으로 바꾼다
        for sql, values in said:
            link.execute(sql, values)
        rows = link.execute("SELECT version, improves FROM features WHERE request = %s ORDER BY version", (request,)).fetchall()
        source = link.execute("SELECT source FROM requests WHERE id = %s", (request,)).fetchone()
        seen = json.dumps([when.isoformat() for when in asked.seen])
        row = (mine, asked.key, asked.kind, asked.feature, asked.version, asked.raised, asked.state, asked.closed, asked.new, asked.words)
        link.execute(ADD, (*row, json.dumps(asked.ask, ensure_ascii=False), seen, request))  # 장부가 제안을 적는 문장 그대로
        linked = link.execute(READ, (mine,)).fetchone()[-1]
        link.rollback()  # 아무것도 남기지 않는다
    assert rows == [(1, None), (2, 1)] and source == ("사용 기록",)
    assert str(linked) == request  # 제안은 그것을 만든 요청을 가리킨다
    with psycopg.connect(url) as link:
        assert link.execute("SELECT count(*) FROM requests WHERE id = %s", (request,)).fetchone() == (0,)
