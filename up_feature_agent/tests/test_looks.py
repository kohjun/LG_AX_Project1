"""하루에 한 번 시작하기 시험. n8n이 살펴보라고 부르는 줄과, 그 줄을 가져가 살펴보는 일꾼을 본다.

n8n과 Python은 데이터베이스의 표(looks)에서만 만난다. 그래서 n8n 없이도 양쪽을 따로 볼 수 있다.
일꾼은 프로그램 안에만 두는 부름으로 보고, n8n이 돌리는 문장과 흐름을 만드는 파일은 그대로 읽어 본다.
진짜 PostgreSQL에 적는 시험은 UP_TEST_DATABASE_URL을 준 때만 돈다. node가 없으면 n8n 파일을 돌려 보는 시험은 건너뛴다.
"""

import json
import os
import shutil
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

import pytest

from maker import daily
from maker.daily import ASKED, BROKE, NOTHING, OFFERED, UNMADE, serve, told
from maker.model import Busy
from store.journal import SCHEMA
from store.looks import Call, Calls, connected
from store.usage import Unread
from watch.signals import UNDONE, Signal
from watch.suggest import FAILED, raised

from tests.test_suggestions import LATE_ONE, NOW

N8N = Path(__file__).resolve().parent.parent / "n8n"
GONE = Signal(UNDONE, "night", 1, (datetime(2027, 1, 4, 20), datetime(2027, 1, 7, 9)), {"days": 2})
real = pytest.mark.skipif(not os.environ.get("UP_TEST_DATABASE_URL"), reason="UP_TEST_DATABASE_URL을 준 때만 진짜 PostgreSQL로 본다")
node = pytest.mark.skipif(shutil.which("node") is None, reason="node가 있을 때만 n8n에 넣는 파일을 돌려 본다")


class Asked:
    """프로그램 안에만 두는 부름. 줄 것을 차례대로 주고, 닫은 것을 적어 둔다. 오류를 넣어 두면 그 차례에 낸다."""

    def __init__(self, *waiting) -> None:
        self.waiting, self.closed = list(waiting), []

    def take(self):
        one = self.waiting.pop(0) if self.waiting else None
        if isinstance(one, Exception):
            raise one
        return one

    def done(self, id, outcome, note=""):
        self.closed.append((id, outcome, note))
        return True


def call(id: int) -> Call:
    return Call(id, "n8n", NOW)


# 살펴본 결과를 적을 말


def test_outcome_says_what_came_of_the_look():
    assert told(None) == (NOTHING, "")
    assert told(raised(LATE_ONE, NOW, "6시 반까지 끝나게 고칠까요?", new=2)) == (OFFERED, "night v1, 시각이 어긋남 → v2")
    assert told(raised(GONE, NOW, "어떤 점이 불편하셨나요?")) == (ASKED, "night v1, 되돌림")
    assert told(raised(LATE_ONE, NOW, state=FAILED)) == (UNMADE, "night v1, 시각이 어긋남")


def test_outcome_words_are_the_ones_the_table_takes():
    table = SCHEMA.read_text(encoding="utf-8").split("CREATE TABLE IF NOT EXISTS looks")[1].split(");")[0]
    assert all(f"'{word}'" in table for word in (NOTHING, OFFERED, ASKED, UNMADE, BROKE))


# 일꾼


def test_worker_looks_once_for_each_call_and_writes_down_what_came_of_it():
    calls, rested, said = Asked(call(1), None, call(2)), [], []
    found = iter([raised(LATE_ONE, NOW, "고칠까요?", new=2), None])
    serve(calls, lambda: next(found), rest=rested.append, say=said.append, rounds=3)
    assert calls.closed == [(1, OFFERED, "night v1, 시각이 어긋남 → v2"), (2, NOTHING, "")]
    assert rested == [daily.EVERY]  # 부름이 없을 때만 쉰다
    assert said == ["1번 부름(n8n)을 받아 살펴봅니다.", "  제안함: night v1, 시각이 어긋남 → v2", "2번 부름(n8n)을 받아 살펴봅니다.", "  꺼낼 것 없음"]


def test_worker_does_nothing_until_it_is_called():
    looked = []
    serve(Asked(), lambda: looked.append(1), rest=lambda seconds: None, say=lambda text: None, rounds=5)
    assert looked == []  # 부르지 않으면 살펴보지 않는다. AI도 부르지 않는다


def test_worker_keeps_going_when_a_look_breaks():
    calls, tries = Asked(call(1), call(2)), []

    def once():
        tries.append(1)
        if len(tries) == 1:
            raise Busy(today=True)

    serve(calls, once, rest=lambda seconds: None, say=lambda text: None, rounds=2)
    assert calls.closed == [(1, BROKE, "Busy: AI를 오늘 쓸 수 있는 횟수를 다 썼습니다. 내일 다시 해 주세요."), (2, NOTHING, "")]


def test_worker_says_once_that_calls_cannot_be_read_and_carries_on():
    calls, said, rested = Asked(Unread("꺼져 있음"), Unread("꺼져 있음"), None, call(1)), [], []
    serve(calls, lambda: None, every=7, rest=rested.append, say=said.append, rounds=4)
    assert said[:2] == ["부름을 읽지 못했습니다. 읽힐 때까지 7초마다 다시 봅니다. (Unread: 꺼져 있음)", "부름이 다시 읽힙니다."]
    assert rested == [7, 7, 7] and calls.closed == [(1, NOTHING, "")]


def test_worker_survives_a_result_that_cannot_be_written_down():
    class Full(Asked):
        def done(self, id, outcome, note=""):
            raise Unread("꺼져 있음")

    said = []
    serve(Full(call(1), call(2)), lambda: None, rest=lambda seconds: None, say=said.append, rounds=2)
    assert said.count("  결과를 적지 못했습니다. (Unread: 꺼져 있음)") == 2  # 두 번째 부름도 받았다


# 명령


def test_command_refuses_words_it_does_not_know(capsys):
    assert daily.main(["--often"]) == 2 and "--wait" in capsys.readouterr().out


def test_command_looks_once_and_finds_nothing_on_an_unused_washer(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("UP_HOME", str(tmp_path))
    monkeypatch.setattr(daily, "connected", lambda: object())  # AI가 연결된 것으로 친다. 신호가 없으면 부르지 않는다
    assert daily.main([]) == 0 and capsys.readouterr().out.startswith("꺼낼 제안이 없습니다.")


def test_command_closes_what_it_opened_after_a_look(tmp_path, monkeypatch):
    """일꾼은 며칠씩 켜 둔다. 살펴볼 때마다 이은 것은 끝나면 닫는다."""
    from store import installs, journal, suggestions, usage

    closed = []

    class Used(usage.Quiet):
        def close(self):
            closed.append("쓴 기록")

    class Ledger(suggestions.Kept):
        def shut(self):
            closed.append("장부")

    class Noted(journal.Silent):
        def shut(self):
            closed.append("요청 기록")

    class Held:
        def close(self):
            closed.append("설치 기록")

    monkeypatch.setenv("UP_HOME", str(tmp_path))
    monkeypatch.setattr(daily, "connected", lambda: object())
    monkeypatch.setattr(usage, "connected", lambda home: Used())
    monkeypatch.setattr(suggestions, "connected", lambda home: Ledger())
    monkeypatch.setattr(journal, "connected", Noted)
    monkeypatch.setattr(installs, "connected", lambda home: Held())
    assert daily.main([]) == 0 and closed == ["쓴 기록", "장부", "요청 기록", "설치 기록"]


def test_command_cannot_wait_for_calls_without_a_database(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("UP_HOME", str(tmp_path))
    monkeypatch.setattr(daily, "connected", lambda: object())
    assert connected(tmp_path / "washer") is None  # 시험에서는 데이터베이스를 꺼 둔다
    assert daily.main(["--wait"]) == 1 and "부름을 기다릴 수 없습니다" in capsys.readouterr().out


def test_command_does_not_start_without_an_ai(monkeypatch, capsys):
    monkeypatch.setattr(daily, "connected", lambda: None)
    assert daily.main(["--wait"]) == 1 and "AI가 연결되지 않아" in capsys.readouterr().out


# n8n에 넣는 파일


@node
def test_flows_are_made_from_the_files_in_this_folder(tmp_path):
    env = {**os.environ, "UP_NOTIFY_URL": "", "UP_DB_PASSWORD": "시험용"}
    subprocess.run(["node", str(N8N / "bake.js"), str(tmp_path)], check=True, env=env)
    notify, look = json.loads((tmp_path / "workflow.json").read_text(encoding="utf-8"))
    assert (tmp_path / "ids.txt").read_text(encoding="utf-8").split() == [notify["id"], look["id"]] == ["upNotifyOnChange", "upLookOnceADay"]
    every, ask = look["nodes"]
    assert every["parameters"] == {"rule": {"interval": [{"field": "minutes", "minutesInterval": 10}]}}
    assert ask["parameters"]["query"] == (N8N / "ask.sql").read_text(encoding="utf-8")
    assert notify["nodes"][1]["parameters"]["query"] == (N8N / "find.sql").read_text(encoding="utf-8")
    assert look["connections"] == {every["name"]: {"main": [[{"node": ask["name"], "type": "main", "index": 0}]]}}
    start = (N8N / "start.sh").read_text(encoding="utf-8")
    assert "ids.txt" in start and "upNotifyOnChange" not in start  # 흐름의 번호는 bake.js 한 곳에만 있다


def said(*rows: dict, to: str = "https://hooks.example/시험") -> list[str]:
    """n8n의 Code 상자가 하듯 say.js를 돌려 보낼 말을 받는다."""
    script = (
        'const fs = require("fs");'
        'const rows = JSON.parse(process.argv[2]);'
        'const run = new Function("to", "$input", fs.readFileSync(process.argv[1], "utf8"));'
        "const out = run(process.argv[3], { all: () => rows.map((json) => ({ json })) });"
        "console.log(JSON.stringify(out.map((one) => one.json.body.text)));"
    )
    done = subprocess.run(["node", "-e", script, str(N8N / "say.js"), json.dumps(rows), to], capture_output=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


@node
def test_a_fix_nobody_asked_for_is_not_called_something_the_customer_asked_for():
    fix = {"id": "change:1", "text": "1월 4일부터 …", "title": "밤 탈수", "why": "", "source": "사용 기록"}
    asked = {**fix, "source": "고객의 말"}
    assert said({**fix, "status": "승인 대기"}, {**fix, "status": "설치됨"}, {**fix, "status": "되돌림"}) == [
        "쓰시는 모습을 보고 '밤 탈수' 기능을 고쳐 봤어요. 앱에서 달라지는 것을 보고 바꿀지 정해 주세요.",
        "'밤 탈수' 기능을 고친 것으로 바꿨어요.",
        "고친 '밤 탈수' 기능을 되돌렸어요.",
    ]
    assert said({**asked, "status": "승인 대기"}, {**asked, "status": "설치됨"}, {**asked, "status": "되돌림"}) == [
        "'밤 탈수' 기능이 준비됐어요. 앱에서 시간표를 보고 세탁기에 넣을지 정해 주세요.",
        "'밤 탈수' 기능을 세탁기에 넣었어요.",
        "'밤 탈수' 기능을 세탁기에서 뺐어요.",
    ]
    assert said({"id": "notice:1", "status": "알림", "text": "헹굼이 끝났어요.", "title": "06:08", "why": "", "source": ""}) == [
        "세탁기가 알려 드려요: 헹굼이 끝났어요. (세탁기 시계 06:08)"
    ]
    assert said({**fix, "status": "승인 대기"}, to="") == []  # 알릴 곳이 없으면 보내지 않는다


# 진짜 데이터베이스


@real
def test_real_database_call_waits_for_a_worker_and_is_closed_once():
    import psycopg

    url = os.environ["UP_TEST_DATABASE_URL"]
    mine = f"test-{uuid.uuid4().hex[:12]}"  # n8n은 appliances에 있는 가전만 부른다. 이 이름은 거기에 없어 n8n이 건드리지 않는다
    calls = Calls(url, mine)
    try:
        assert calls.take() is None
        assert calls.ask("시험") is True and calls.ask("시험") is False  # 가져가지 않은 부름이 있으면 쌓지 않는다
        first = calls.take()
        assert (first.by, first.outcome, first.ended) == ("시험", "", None) and first.started is not None
        assert calls.take() is None  # 한 번만 가져간다
        assert calls.ask("시험") is True  # 가져간 뒤에는 다시 부를 수 있다
        assert calls.done(first.id, OFFERED, "night v1, 시각이 어긋남 → v2") is True
        assert calls.done(first.id, NOTHING) is False  # 이미 닫았다
        newest, oldest = calls.read()
        assert (oldest.id, oldest.outcome, oldest.note) == (first.id, OFFERED, "night v1, 시각이 어긋남 → v2") and oldest.ended is not None
        assert (newest.started, newest.outcome) == (None, "")
        for word in (NOTHING, ASKED, UNMADE, BROKE):  # 일꾼이 적는 말을 표가 모두 받는다
            assert calls.done(calls.take().id, word) is True and calls.ask("시험") is True

        stuck = calls.take()  # 가져가서 살펴보다가 일꾼이 꺼졌다
        with psycopg.connect(url, autocommit=True) as link:
            link.execute("UPDATE looks SET started_at = now() - interval '2 hours' WHERE id = %s", (stuck.id,))
        assert calls.take() is None
        assert [(one.id, one.outcome, one.note) for one in calls.read(1)] == [(stuck.id, BROKE, "살펴보다가 멈춤")]
    finally:
        calls.shut()
        with psycopg.connect(url, autocommit=True) as link:
            link.execute("DELETE FROM looks WHERE appliance = %s", (mine,))


@real
def test_real_database_n8n_calls_each_appliance_once_a_day():
    """n8n이 10분마다 돌리는 ask.sql을 그대로 돌려 본다. 넣은 줄은 끝에 모두 되돌려서(rollback) 데이터베이스에 남지 않는다."""
    import psycopg

    url, ask = os.environ["UP_TEST_DATABASE_URL"], (N8N / "ask.sql").read_text(encoding="utf-8")
    with psycopg.connect(url, autocommit=True) as link:
        link.execute(SCHEMA.read_text(encoding="utf-8"))
    with psycopg.connect(url) as link:
        try:
            mine = f"test-{uuid.uuid4().hex[:12]}"
            link.execute("INSERT INTO appliances (id) VALUES (%s)", (mine,))
            called = lambda: [name for _, name in link.execute(ask).fetchall() if name == mine]  # noqa: E731

            assert called() == [mine]
            assert called() == []  # 오늘은 이미 불렀다. 10분마다 돌려도 줄은 하나다
            link.execute("UPDATE looks SET asked_at = now() - interval '1 day' WHERE appliance = %s", (mine,))
            assert called() == []  # 어제의 부름을 아직 아무도 가져가지 않았다. 쌓지 않는다
            link.execute("UPDATE looks SET started_at = now(), ended_at = now(), outcome = %s WHERE appliance = %s", (NOTHING, mine))
            assert called() == [mine]  # 어제 것은 일꾼이 끝냈고 오늘은 아직 부르지 않았다
            assert link.execute("SELECT asked_by, started_at FROM looks WHERE appliance = %s ORDER BY id DESC LIMIT 1", (mine,)).fetchone() == ("n8n", None)
        finally:
            link.rollback()


@real
def test_real_database_tells_where_a_request_came_from_and_keeps_quiet_about_a_fix_that_failed():
    """find.sql을 그대로 돌려 본다. 쓰는 모습을 보고 고치다 만 것은 알리지 않는다. 고객은 그런 일을 시킨 적이 없다."""
    import psycopg

    url, find = os.environ["UP_TEST_DATABASE_URL"], (N8N / "find.sql").read_text(encoding="utf-8")
    with psycopg.connect(url, autocommit=True) as link:
        link.execute(SCHEMA.read_text(encoding="utf-8"))
    with psycopg.connect(url) as link:
        try:
            cases = [("사용 기록", "승인 대기"), ("사용 기록", "못 만듦"), ("고객의 말", "못 만듦")]
            for source, status in cases:
                request = str(uuid.uuid4())
                link.execute("INSERT INTO requests (id, source, text, status) VALUES (%s, %s, '시험: 고치기', '접수')", (request, source))
                link.execute("UPDATE requests SET status = %s WHERE id = %s", (status, request))
            link.execute("UPDATE request_changes c SET at = now() - interval '5 seconds' FROM requests r WHERE r.id = c.request AND r.text = '시험: 고치기'")
            found = sorted((row[5], row[1]) for row in link.execute(find).fetchall() if row[2] == "시험: 고치기")
            assert found == [("고객의 말", "못 만듦"), ("사용 기록", "승인 대기")]
        finally:
            link.rollback()
