"""요청 기록 시험. 집이 상태가 바뀔 때마다 기록에 무엇을 적는지 본다.

기록 자리에는 받은 것을 적어 두기만 하는 대역을 앉힌다. 진짜 PostgreSQL에 적히는지는 맨 아래 시험이 보는데,
UP_TEST_DATABASE_URL을 준 때만 돈다(그 데이터베이스에 표를 만들고 시험이 넣은 줄은 지운다).
"""

import os
import uuid
from dataclasses import replace
from pathlib import Path

import pytest

from maker.make import Talk, Try
from maker.recorded import Recorded
from screen.home import Home
from store.journal import SCHEMA, Journal, Silent, connected

ASKED = "밤에는 살살 탈수해 줘."  # 되묻고 나서 만든다
PLAIN = "평일에는 소리를 끄고 주말에는 켜 줘. 그다음 헹굼 한 번, 800으로 6분 탈수하고 휴대폰으로 알려 줘."  # 바로 만든다
DANGER = "120도로 삶아 줘."  # 못 만든다


class Noted(Silent):
    """받은 것을 차례대로 적어 두는 기록."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def open(self, text, source="고객의 말"):
        self.calls.append(("open", text))
        return "r1"

    def mark(self, request, status, **known):
        self.calls.append(("mark", request, status, known))

    def fill(self, request, **known):
        self.calls.append(("fill", request, known))

    def end(self, request, why):
        self.calls.append(("end", request, why))

    def back(self, feature, version):
        self.calls.append(("back", feature, version))

    def spec(self, request, round, design):
        self.calls.append(("spec", request, round, design))

    def tested(self, request, attempt, scenes):
        self.calls.append(("tested", request, attempt, scenes))

    def pack(self, request, feature, version, title, code, scenes, improves=None):
        self.calls.append(("pack", request, feature, version, title, code, scenes))

    def wrote(self, request, attempt, code, problems):
        self.calls.append(("wrote", request, attempt, code, problems))

    def push(self, text, clock=""):
        self.calls.append(("push", text, clock))

    def statuses(self) -> list[str]:
        return [call[2] for call in self.calls if call[0] == "mark"]

    def of(self, kind: str) -> list[tuple]:
        return [call for call in self.calls if call[0] == kind]


@pytest.fixture
def noted() -> Noted:
    return Noted()


@pytest.fixture
def home(tmp_path, noted) -> Home:
    return Home(tmp_path, Recorded(), noted)


def test_plain_request_is_written_from_receipt_to_install(home, noted):
    home.say(PLAIN)
    assert noted.calls[0] == ("open", PLAIN)
    assert noted.statuses() == ["설계됨", "검사 통과", "시험 통과", "승인 대기"]
    waiting = noted.calls[-1][3]
    assert waiting["title"] == home.offer.title and waiting["feature"] and waiting["version"] == 1

    home.say("넣어 줘")
    put = noted.calls[-1]
    assert put[:3] == ("mark", "r1", "설치됨")
    assert put[3] == {"feature": waiting["feature"], "version": 1}


def test_asking_back_is_written_each_time_and_the_lane_is_filled(home, noted):
    home.say(ASKED)
    assert noted.statuses() == ["되묻는 중"]
    assert ("fill", "r1", {"lane": "되묻기"}) in noted.calls

    home.say(home.model.answer(ASKED))
    assert noted.statuses()[-1] == "승인 대기"
    assert [call for call in noted.calls if call[0] == "open"] == [("open", ASKED)]  # 대답은 새 요청이 아니다


def test_an_answer_is_written_as_received_again_so_the_answered_question_is_not_the_latest_status(home, noted):
    home.say(ASKED)
    home.say(home.model.answer(ASKED))
    assert noted.statuses() == ["되묻는 중", "접수", "설계됨", "검사 통과", "시험 통과", "승인 대기"]  # 대답하자마자 '접수'. n8n은 가장 새 상태만 알린다
    assert home.trail == ["접수", "되묻는 중", "설계됨", "검사 통과", "시험 통과", "승인 대기"]  # 화면이 보여 주는 길은 그대로다


def test_an_answer_that_was_not_taken_puts_the_record_back_to_waiting(home, noted):
    home.say(ASKED)
    home.say("준비하지 않은 대답이에요")
    assert home.status == "되묻는 중" and noted.statuses() == ["되묻는 중", "접수", "되묻는 중"]


def test_what_cannot_be_made_is_written_with_the_reason_the_customer_heard(home, noted):
    home.say(DANGER)
    assert noted.statuses() == ["못 만듦"]
    assert ("fill", "r1", {"why": home.messages[-1]["text"]}) in noted.calls


def test_declining_and_giving_up_end_the_request_without_a_new_status(home, noted):
    home.say(PLAIN)
    home.say("넣지 마")
    assert noted.calls[-1] == ("end", "r1", "넣지 않음")

    home.say(ASKED)
    home.say("그만둘래요")
    assert noted.calls[-1] == ("end", "r1", "그만둠")
    assert "넣지 않음" not in noted.statuses() and "그만둠" not in noted.statuses()


def test_rolling_back_names_the_feature_that_left_the_washer(home, noted):
    home.say(PLAIN)
    home.say("넣어 줘")
    put = noted.calls[-1][3]
    home.say("되돌려 줘")
    assert noted.calls[-1] == ("back", put["feature"], put["version"])


def test_the_spec_each_scene_result_and_the_passed_code_are_written(home, noted):
    home.say(PLAIN)
    (spec,) = noted.of("spec")
    assert spec[1:3] == ("r1", 0) and spec[3]["lane"] == "만들기" and spec[3]["said"]

    (tested,) = noted.of("tested")  # 준비한 답은 첫 코드로 통과한다
    assert tested[1:3] == ("r1", 1)
    assert [run["scene"] for run in tested[3]] == [result.title for result in home.last.results]
    assert all(run["passed"] and run["log"]["problems"] == [] and run["log"]["timetable"] for run in tested[3])

    (wrote,) = noted.of("wrote")
    assert wrote[1:] == ("r1", 1, home.last.code, [])  # 통과한 코드는 틀린 것이 없다

    (pack,) = noted.of("pack")
    waiting = noted.calls[-1]
    assert noted.calls.index(pack) < noted.calls.index(waiting)  # 코드가 적힌 뒤에 '승인 대기'가 알려진다
    assert pack[2:4] == (waiting[3]["feature"], waiting[3]["version"])
    assert pack[5] == home.last.code and pack[6] == list(home.last.scenes)


def test_a_spec_is_written_for_every_round_and_nothing_is_packed_before_it_passes(home, noted):
    home.say(ASKED)
    assert [(call[2], call[3]["lane"]) for call in noted.of("spec")] == [(0, "되묻기")]
    assert not noted.of("tested") and not noted.of("pack")

    home.say(home.model.answer(ASKED))
    assert [(call[2], call[3]["lane"]) for call in noted.of("spec")] == [(0, "되묻기"), (1, "만들기")]
    assert len(noted.of("pack")) == 1

    home.say("넣지 마")
    home.say(DANGER)
    assert noted.of("spec")[-1][3]["lane"] == "못 만듦"
    assert len(noted.of("tested")) == 1 and len(noted.of("pack")) == 1  # 못 만드는 요청은 코드도 시험도 없다


def test_code_the_checker_blocked_is_written_as_one_failed_run_without_a_scene(home, noted):
    home.say(PLAIN)
    blocked = Try("import os", ("검사기가 막음. 1번째 줄: 허용하지 않은 것: import",))
    home.talk, home.request = Talk(PLAIN), "r2"
    home._record(replace(home.last, status="못 만듦", tries=(blocked, *home.last.tries)))
    first, second = noted.of("tested")[-2:]
    assert first[1:] == ("r2", 1, [{"scene": "", "passed": False, "log": {"problems": list(blocked.problems)}}])
    assert second[2] == 2 and all(run["passed"] for run in second[3])
    assert [call[1:] for call in noted.of("wrote")[-2:]] == [("r2", 1, "import os", list(blocked.problems)), ("r2", 2, home.last.code, [])]  # 떨어진 코드도 남는다


def test_what_the_washer_tells_the_phone_is_written_once_with_the_washer_clock(home, noted):
    home.say(PLAIN)
    home.say("넣어 줘")
    home.press("start")
    at, text = next((at, text) for at, text in home.machine.run.washer.notes if text.startswith("알림: "))
    home.press("note", at - 1)
    assert not noted.of("push")  # 화면이 아직 그 시각에 닿지 않았다
    home.press("note", at)
    home.press("note", at)
    home.press("done")
    assert noted.of("push") == [("push", text.removeprefix("알림: "), home.machine.run.washer.clock(at))]


def test_home_works_the_same_when_nothing_is_written(tmp_path):
    home = Home(tmp_path, Recorded())  # 기록을 주지 않았다
    home.say(PLAIN)
    home.say("넣어 줘")
    assert home.status == "설치됨" and home.request is None


def test_records_are_off_in_tests_and_unknown_columns_are_refused():
    assert isinstance(connected(), Silent)  # conftest가 꺼 두었다
    with pytest.raises(ValueError, match="없는 칸"):
        Journal("postgresql://nowhere").mark("r1", "접수", password="x")


def test_one_link_is_kept_and_a_broken_one_is_made_again_once(monkeypatch):
    import psycopg

    made: list = []

    class Link:
        def __init__(self) -> None:
            self.closed, self.ran, self.broken = False, [], False

        def execute(self, sql, values=None):
            if self.broken:
                raise psycopg.OperationalError("끊김")
            self.ran.append(sql)

        def close(self) -> None:
            self.closed = True

    def connect(url, **how):
        assert how["autocommit"]  # 문장마다 바로 적힌다
        made.append(Link())
        return made[-1]

    monkeypatch.setattr(psycopg, "connect", connect)
    journal = Journal("postgresql://시험")
    assert journal.open("탈수해 줘") and journal.open("헹궈 줘")
    assert len(made) == 1 and len(made[0].ran) == 3  # 한 번 이어서 표를 만들고 두 줄을 적었다

    made[0].broken = True  # 데이터베이스를 다시 켠 것처럼 이어 둔 연결이 끊겼다
    assert journal.open("불려 줘") and not journal.trouble
    assert len(made) == 2 and made[0].closed and len(made[1].ran) == 1  # 새로 이어서 적었다. 표는 다시 만들지 않는다

    made[1].broken = True
    monkeypatch.setattr(psycopg, "connect", lambda url, **how: made[1])  # 새로 이어도 끊겨 있다
    assert journal.open("삶아 줘") is None and journal.trouble  # 한 번만 다시 해 보고 그만둔다


def test_a_database_that_is_down_costs_one_wait_and_then_rests():
    ticks = iter([0.0, 0.0, 1.0, 1.0, 40.0, 40.0])
    journal = Journal("postgresql://up:x@127.0.0.1:1/up", clock=lambda: next(ticks))
    assert journal.open("탈수해 줘") is None and journal.trouble  # 이어 보고 실패했다
    assert journal.open("탈수해 줘") is None  # 쉬는 동안에는 이어 보지 않는다(시계를 한 번만 본다)
    assert next(ticks) == 1.0


@pytest.mark.skipif(not os.environ.get("UP_TEST_DATABASE_URL"), reason="UP_TEST_DATABASE_URL을 준 때만 진짜 PostgreSQL로 본다")
def test_real_database_keeps_every_change_and_the_latest_status():
    import psycopg

    url = os.environ["UP_TEST_DATABASE_URL"]
    journal = Journal(url)
    request = journal.open("시험: 밤에는 살살 탈수해 줘")
    assert request and not journal.trouble
    journal.mark(request, "되묻는 중")
    journal.mark(request, "되묻는 중")  # 두 번째로 되물은 것도 한 줄로 남는다
    journal.fill(request, lane="만들기")  # 상태를 적지 않으면 변화로 남지 않는다
    journal.mark(request, "승인 대기", title="시험 기능", feature="test-feature", version=7)
    journal.mark(request, "설치됨", feature="test-feature", version=7)
    journal.back("test-feature", 7)
    journal.spec(request, 0, {"lane": "되묻기", "title": "", "said": [], "assumed": [], "asks": [{"about": "언제", "question": "밤은 몇 시부터인가요?"}], "why": "", "scenes": []})
    journal.spec(request, 1, {"lane": "만들기", "title": "시험 기능", "said": [{"what": "밤 탈수", "value": "400"}], "assumed": [], "asks": [], "why": "", "scenes": [{"title": "밤"}]})
    journal.tested(request, 1, [{"scene": "", "passed": False, "log": {"problems": ["검사기가 막음."]}}])
    journal.tested(request, 2, [{"scene": "밤", "passed": True, "log": {"problems": [], "timetable": [["22:00", "탈수 400, 5분"]]}}, {"scene": "낮", "passed": True, "log": {"problems": []}}])
    journal.pack(request, "test-feature", 7, "시험 기능", "def run(washer):\n    washer.spin(400, 5)\n", [{"title": "밤"}])
    journal.wrote(request, 1, "import os", ["검사기가 막음."])
    journal.wrote(request, 2, "def run(washer):\n    washer.spin(400, 5)\n", [])
    assert not journal.trouble
    try:
        with psycopg.connect(url) as link:
            wrote = link.execute("SELECT attempt, code LIKE 'import%%', passed, problems->>0 FROM attempts WHERE request = %s ORDER BY id", (request,)).fetchall()
        assert wrote == [(1, True, False, "검사기가 막음."), (2, False, True, None)]
        with psycopg.connect(url) as link:
            specs = link.execute("SELECT round, lane, asks->0->>'question', said->0->>'value', jsonb_array_length(scenes) FROM specs WHERE request = %s ORDER BY id", (request,)).fetchall()
            runs = link.execute("SELECT attempt, scene, passed, log->'timetable'->0->>1 FROM test_runs WHERE request = %s ORDER BY id", (request,)).fetchall()
            packed = link.execute("SELECT feature, version, title, appliances, code LIKE 'def run%%', scenes->0->>'title' FROM features WHERE request = %s", (request,)).fetchall()
        assert specs == [(0, "되묻기", "밤은 몇 시부터인가요?", None, 0), (1, "만들기", None, "400", 1)]
        assert runs == [(1, "", False, None), (2, "밤", True, "탈수 400, 5분"), (2, "낮", True, None)]
        assert packed == [("test-feature", 7, "시험 기능", ["washer"], True, "밤")]
        with psycopg.connect(url) as link:
            row = link.execute("SELECT status, lane, title, feature, version, ended FROM requests WHERE id = %s", (request,)).fetchone()
            changes = [status for (status,) in link.execute("SELECT status FROM request_changes WHERE request = %s ORDER BY id", (request,))]
            with pytest.raises(psycopg.errors.CheckViolation):
                link.execute("UPDATE requests SET status = '아무 이름' WHERE id = %s", (request,))
        assert row == ("되돌림", "만들기", "시험 기능", "test-feature", 7, "")
        assert changes == ["접수", "되묻는 중", "되묻는 중", "승인 대기", "설치됨", "되돌림"]
    finally:
        with psycopg.connect(url) as link:
            for table in ("specs", "test_runs", "features", "attempts", "request_changes"):
                link.execute(f"DELETE FROM {table} WHERE request = %s", (request,))
            link.execute("DELETE FROM requests WHERE id = %s", (request,))


FIND = (Path(__file__).resolve().parent.parent / "n8n" / "find.sql").read_text(encoding="utf-8")


@pytest.mark.skipif(not os.environ.get("UP_TEST_DATABASE_URL"), reason="UP_TEST_DATABASE_URL을 준 때만 진짜 PostgreSQL로 본다")
def test_real_database_finds_what_to_tell_and_gives_up_after_five_tries():
    """n8n이 돌리는 find.sql을 그대로 돌려 본다. 넣은 줄은 끝에 모두 되돌려서(rollback) 데이터베이스에 남지 않고, 켜져 있는 n8n도 보지 못한다."""
    import psycopg

    url = os.environ["UP_TEST_DATABASE_URL"]
    with psycopg.connect(url, autocommit=True) as link:
        link.execute(SCHEMA.read_text(encoding="utf-8"))
    with psycopg.connect(url) as link:
        try:
            asked, answered = (str(uuid.uuid4()) for _ in range(2))
            for request in (asked, answered):
                link.execute("INSERT INTO requests (id, source, text, status) VALUES (%s, '고객의 말', '시험: 찾기', '접수')", (request,))
                link.execute("UPDATE requests SET status = '되묻는 중' WHERE id = %s", (request,))
            link.execute("UPDATE requests SET status = '접수' WHERE id = %s", (answered,))  # 물음에 바로 대답했다
            link.execute("INSERT INTO notices (text, clock) VALUES ('시험: 코스가 끝났어요', '07:10')")
            link.execute("UPDATE request_changes SET at = now() - interval '5 seconds' WHERE request IN (%s, %s)", (asked, answered))
            mine = lambda rows: [row[1:3] for row in rows if row[2].startswith("시험: ")]  # noqa: E731

            assert mine(link.execute(FIND).fetchall()) == [("되묻는 중", "시험: 찾기"), ("알림", "시험: 코스가 끝났어요")]  # 대답한 요청의 물음은 알리지 않는다
            assert mine(link.execute(FIND).fetchall()) == []  # 방금 보내 본 것은 쉬었다가 다시 찾는다

            link.execute("UPDATE request_changes SET tried_at = now() - interval '31 seconds' WHERE request = %s", (asked,))
            link.execute("UPDATE notices SET tried_at = now() - interval '29 seconds' WHERE text LIKE '시험: %%'")
            assert mine(link.execute(FIND).fetchall()) == [("되묻는 중", "시험: 찾기")]  # 30초가 지난 것만

            link.execute("UPDATE request_changes SET tries = 5, tried_at = now() - interval '1 hour' WHERE request = %s", (asked,))
            link.execute("UPDATE notices SET tries = 4, tried_at = now() - interval '5 minutes' WHERE text LIKE '시험: %%'")
            assert mine(link.execute(FIND).fetchall()) == [("알림", "시험: 코스가 끝났어요")]  # 다섯 번 보낸 것은 더 보내지 않는다
            assert link.execute("SELECT tries FROM notices WHERE text LIKE '시험: %%'").fetchone() == (5,)
        finally:
            link.rollback()
