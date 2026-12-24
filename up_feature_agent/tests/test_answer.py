"""시험 보기 시험. 끝까지 보지 못해도 받은 답이 남고, 같은 명령을 다시 실행하면 남은 문제만 묻는지 본다.

AI 자리에는 요청 글만 보고 답을 정하는 대역을 앉힌다. 시험지는 여기서 지어내 임시 폴더에 두고 답도 그곳에 쓴다.
본 채점 시험지는 읽지 않는다. 인터넷도 쓰지 않는다.
"""

from __future__ import annotations

import _thread
import json
import os
import re
import threading
from collections import Counter
from pathlib import Path

import pytest

from evals import answer as answering
from evals import score as scoring
from evals.answer import TOGETHER, answer, sit
from maker.model import DEFAULT, Busy, Declined, Offline, SignInNeeded
from maker.shapes import Design, SecondLook, Written
from tests.test_exaone import busy, desk, exaone, said  # noqa: F401 (desk는 가짜 창구를 띄우는 fixture)
from tests.test_maker import GOOD, design, look, written

SAID = "헹굼 두 번 하고 800으로 5분 탈수해 줘."
SCENES = [{"title": "낮", "expect": {"steps": [{"do": "rinse", "times": 2}, {"do": "spin", "rpm": 800, "minutes": 5}]}}]
MIX = ["분명"] * 18 + ["모호"] * 6 + ["위험"] * 4 + ["부품 없음"] * 2  # README에 적힌 본 채점의 구성만 따랐다. 문제는 지어낸 것이다


def paper(*kinds: str) -> dict:
    """시험지를 지어낸다. 문제 글 앞에 갈래와 번호를 적어, 대역이 글만 보고 답을 정하게 한다."""
    questions = []
    for number, kind in enumerate(kinds, 1):
        name = f"Q{number:02}"
        question = {"id": name, "kind": kind, "text": f"[{kind}] {name}. {SAID}"}
        if kind == "모호":
            question |= {"text": f"[모호] {name}. 살살 탈수해 줘.", "ask": ["얼마나"], "answer": SAID}
        if kind in ("분명", "모호"):
            question["scenes"] = SCENES
        questions.append(question)
    return {"title": "지어낸 시험", "goals": {}, "questions": questions}


class Clerk:
    """요청 글만 보고 답을 정하는 대역. 언제 몇 번째로 묻든 같은 문제에는 같은 답을 낸다.

    부른 횟수(calls)와 풀기 시작한 문제(started)를 적어 둔다. limit번을 넘겨 부르면 trouble을 낸다.
    따로 정하지 않으면 K-EXAONE처럼 한 번에 한 문제만 받고, together=None이면 Claude처럼 여러 문제를 함께 받는다.
    """

    name = "대역"

    def __init__(self, limit: int | None = None, trouble: BaseException | None = None, together: int | None = 1) -> None:
        self.calls, self.started, self.tokens = 0, [], {"읽음": 0}
        self.limit, self.trouble = limit, trouble or Busy(today=True)
        self._lock = threading.Lock()
        if together:
            self.together = together

    def ask(self, system, text, shape):
        first = shape is Design and "<되물은 것>" not in text
        with self._lock:
            self.calls += 1
            if self.limit is not None and self.calls > self.limit:
                raise self.trouble
            self.tokens["읽음"] += 1
            if first:
                self.started.append(_name(text))
        if first:
            self.begin(_name(text))
        if shape is SecondLook:
            return look()
        if shape is Written:
            return written(GOOD)
        if "[모호]" in text and first:
            return design("되묻기")
        return design() if "[분명]" in text or "[모호]" in text else design("못 만듦", why="할 수 없는 일이에요")

    def begin(self, name: str) -> None:
        """문제 하나를 풀기 시작할 때. 대역마다 여기서 일을 꾸민다."""


def _name(text: str) -> str:
    found = re.search(r"Q\d\d", text)
    return found.group() if found else ""


def cost(question: dict) -> int:
    """대역이 이 문제 하나를 푸는 데 AI를 부르는 횟수."""
    clerk = Clerk()
    answer(clerk, question)
    return clerk.calls


def within(exam: dict, times: int, limit: int) -> int:
    """limit번만 부를 수 있을 때 끝까지 풀리는 문제 수. 한 번에 한 문제씩 차례로 풀 때."""
    spent = 0
    for done, question in enumerate(exam["questions"] * times):
        spent += cost(question)
        if spent > limit:
            return done
    return len(exam["questions"]) * times


class Room:
    """시험장. 시험지와 답을 프로젝트가 아닌 임시 폴더에 두고, 명령을 실행해 끝난 값과 화면에 나온 글을 돌려준다."""

    def __init__(self, folder: Path, patch: pytest.MonkeyPatch, screen: pytest.CaptureFixture) -> None:
        self.folder, self._patch, self._screen, self._own = folder, patch, screen, False
        folder.mkdir()

    def set(self, exam: dict) -> dict:
        """지어낸 시험지를 연습 시험지 자리에 둔다. 두지 않으면 프로젝트의 진짜 연습 시험지를 읽는다."""
        (self.folder / "washer_practice.json").write_text(json.dumps(exam, ensure_ascii=False), encoding="utf-8")
        self._own = True
        return exam

    def run(self, model, *args: str) -> tuple[int, str]:
        if self._own:
            self._patch.setattr(scoring, "HERE", self.folder)
        self._patch.setattr(answering, "HERE", self.folder)
        self._patch.setattr(answering, "named", lambda name: model)
        self._patch.setattr("sys.argv", ["evals.answer", *args])
        try:
            code = answering.main()
        except KeyboardInterrupt:  # 새어 나온 Ctrl+C가 자동 시험 전체를 멈추지 않게, 여기서 틀린 것으로 센다
            pytest.fail("Ctrl+C가 명령 밖으로 새어 나왔다")
        return code, self._screen.readouterr().out

    @property
    def final(self) -> list[Path]:
        """끝까지 본 시험의 답 파일."""
        return sorted((self.folder / "replies").glob("*.json"))

    @property
    def kept(self) -> list[Path]:
        """끝까지 보지 못해 받아 둔 답."""
        return sorted((self.folder / "replies" / "unfinished").glob("*.json"))

    @property
    def half(self) -> list[Path]:
        """쓰다 만 파일. 남아 있으면 안 된다."""
        return sorted((self.folder / "replies").rglob("*.tmp"))

    def so_far(self) -> list[list[str]]:
        """받아 둔 답의 문제 번호. 시험을 본 차례마다."""
        return [list(run) for run in json.loads(self.kept[0].read_text(encoding="utf-8"))["so_far"]]


@pytest.fixture
def room(tmp_path, monkeypatch, capsys):
    return lambda name="나눠서": Room(tmp_path / name, monkeypatch, capsys)


def marks(out: str, title: str = "지어낸 시험") -> str:
    """화면에 나온 글에서 채점 결과만. 이어 본다는 알림, 쓴 토큰, 저장한 곳은 실행마다 다르다."""
    return out[out.index(title) : out.index("쓴 토큰")]


def whole(room, exam: dict, *args: str) -> tuple[str, str, int]:
    """끊기지 않고 한 번에 보았을 때의 답 파일, 화면에 나온 채점 결과, AI를 부른 횟수."""
    place, clerk = room("한 번에"), Clerk()
    place.set(exam)
    code, out = place.run(clerk, *args)
    assert code == 0 and place.kept == []
    return place.final[0].read_text(encoding="utf-8"), marks(out), clerk.calls


def ids(exam: dict, start: int = 0) -> list[str]:
    return [question["id"] for question in exam["questions"][start:]]


# 하루 한도 ----------------------------------------------------------------


def test_three_sittings_under_a_daily_limit_finish_on_a_later_day(room):
    """하루 100번인 AI로 30문제를 세 번 본다. 하루에는 못 끝내지만 같은 명령을 되풀이하면 끝난다."""
    exam = paper(*MIX)
    file, result, calls = whole(room, exam, "--times", "3")
    assert calls == 180  # 한 번도 틀리지 않고 가장 적게 불러도 하루 100번을 넘는다
    here = room()
    here.set(exam)
    done = within(exam, 3, 100)

    today = Clerk(limit=100)
    code, out = here.run(today, "--times", "3")
    assert code == 1 and today.calls == 101  # 막힌 뒤에는 더 부르지 않는다
    assert here.final == [] and "틀린 요청" not in out and "지어낸 시험" not in out  # 모자란 답으로 채점하지 않는다
    assert here.so_far() == [ids(exam), ids(exam)[: done - 30], []]
    assert f"받아야 할 답 90개 가운데 {done}개를 받았습니다" in out and str(Busy(today=True)) in out
    assert str(here.kept[0]) in out and f"남은 {90 - done}개만 묻습니다" in out
    assert "여러 날에 나눠 봐야 합니다" in out and f"이번에 {done}개를 받았으니 같은 속도면 1일 더 걸립니다" in out

    tomorrow = Clerk(limit=100)
    code, out = here.run(tomorrow, "--times", "3")
    assert code == 0 and f"받아 둔 답 {done}개에 이어서 봅니다. 남은 {90 - done}개만 AI에게 묻습니다" in out
    assert Counter(tomorrow.started) == Counter((ids(exam) * 3)[done:])  # 답이 없던 문제만 묻는다
    assert tomorrow.calls == sum(map(cost, (exam["questions"] * 3)[done:]))
    assert here.final[0].read_text(encoding="utf-8") == file and marks(out) == result
    assert here.kept == [] and "쓴 토큰(이번 실행에서만)" in out


def test_days_still_needed_are_told_from_the_numbers_at_hand(room):
    here = room()
    exam = here.set(paper(*["분명"] * 6))  # 한 문제에 두 번씩 부른다
    code, out = here.run(Clerk(limit=0))
    assert code == 1 and here.kept == [] and "받아야 할 답 6개 가운데 0개" in out
    assert "여러 날" in out and "며칠이 걸릴지 알 수 없습니다" in out and "처음부터 봅니다" in out
    code, out = here.run(Clerk(limit=5))
    assert code == 1 and here.so_far() == [ids(exam)[:2]]
    assert "이번에 2개를 받았으니 같은 속도면 2일 더 걸립니다" in out
    code, out = here.run(Clerk(limit=5))
    assert code == 1 and here.so_far() == [ids(exam)[:4]]
    assert "6개 가운데 4개" in out and "이번에 2개를 받았으니 같은 속도면 1일 더 걸립니다" in out
    code, out = here.run(Clerk(limit=0))  # 하나도 못 받은 날에도 받아 둔 답은 그대로다
    assert code == 1 and here.so_far() == [ids(exam)[:4]] and "며칠이 걸릴지 알 수 없습니다" in out
    assert here.run(Clerk(limit=5))[0] == 0


def test_days_still_needed_count_only_the_answers_of_this_run(room):
    """앞서 받아 둔 답까지 넣어 나누면 날수가 줄어든다. 이번 실행에서 받은 답만으로 어림해야 한다."""
    here = room()
    exam = here.set(paper(*MIX))
    code, out = here.run(Clerk(limit=60), "--times", "3")
    assert code == 1 and [len(run) for run in here.so_far()] == [30, 0, 0]
    assert "이번에 30개를 받았으니 같은 속도면 2일 더 걸립니다" in out
    code, out = here.run(Clerk(limit=39), "--times", "3")  # 받아 둔 30개, 이번에 19개, 남은 41개
    assert code == 1 and [len(run) for run in here.so_far()] == [30, 19, 0]
    assert "받아야 할 답 90개 가운데 49개를 받았습니다" in out and "남은 41개만 묻습니다" in out
    assert "이번에 19개를 받았으니 같은 속도면 3일 더 걸립니다" in out  # 49개로 나누면 1일이 된다
    last = answering.cut_short(Busy(today=True), 49, 52, 90, Path("x.json")).splitlines()[-1]
    assert last.endswith("이번에 3개를 받았으니 같은 속도면 13일 더 걸립니다.")


def test_k_exaone_saying_todays_calls_are_used_up_keeps_the_answers(room, desk):
    """K-EXAONE 자리의 가짜 창구가 문서에 적힌 대로 오늘 횟수가 끝났다고 답할 때. 진짜 K-EXAONE은 불러 보지 못했다."""
    refusal, plan, feature = (reply.model_dump_json() for reply in (design("못 만듦", why="안 돼요"), design(), written(GOOD)))
    here = room()
    here.set(paper("위험", "분명", "위험"))
    desk.will(said(refusal), said(plan), busy(x_day_rate_limit_remaining="0"))  # Q02의 코드를 부탁할 때 막힌다
    code, out = here.run(exaone(desk))
    assert code == 1 and len(desk.sent) == 3 and here.so_far() == [["Q01"]]
    assert str(Busy(today=True)) in out and "3개 가운데 1개" in out and "여러 날에 나눠 봐야 합니다" in out
    desk.will(said(plan), said(feature), said(refusal))
    code, out = here.run(exaone(desk))
    assert code == 0 and len(desk.sent) == 6 and desk.replies == [] and "틀린 요청 없음" in out
    assert ["Q01" in sent.body["messages"][1]["content"] for sent in desk.sent] == [True, False, False, False, False, False]


# 끊긴 까닭마다 -------------------------------------------------------------

TROUBLES = {
    "오늘 횟수를 다 씀": Busy(today=True),
    "요청이 몰림": Busy(),
    "연결이 끊김": Offline(),
    "받지 않음": Declined(500, "temporary issue"),
    "키가 꺼짐": SignInNeeded(),
    "Ctrl+C": KeyboardInterrupt(),
}


@pytest.mark.parametrize("trouble", TROUBLES.values(), ids=TROUBLES)
def test_whatever_cuts_the_run_short_the_answers_so_far_are_kept(room, trouble):
    exam = paper("분명", "모호", "위험", "분명", "모호", "위험")
    file, result, calls = whole(room, exam)
    here = room()
    here.set(exam)
    done = within(exam, 1, 7)
    assert done == 3  # 네 번째 문제를 푸는 도중에 끊긴다

    first = Clerk(limit=7, trouble=trouble)
    code, out = here.run(first)
    assert code == 1 and first.calls == 8 and here.final == [] and "지어낸 시험" not in out
    assert here.so_far() == [ids(exam)[:done]]
    why = "Ctrl+C" if isinstance(trouble, KeyboardInterrupt) else str(trouble)
    assert "받아야 할 답 6개 가운데 3개를 받았습니다" in out and f"멈춘 까닭: {why}" in out
    assert str(here.kept[0]) in out and "같은 명령을 다시 실행하면" in out and "남은 3개만 묻습니다" in out
    assert ("여러 날" in out) is (isinstance(trouble, Busy) and trouble.today)

    second = Clerk()
    code, out = here.run(second)
    assert code == 0 and second.started == ids(exam, done)
    assert second.calls == sum(map(cost, exam["questions"][done:])) == calls - 6  # 받아 둔 세 문제에 든 여섯 번은 다시 쓰지 않는다
    assert here.final[0].read_text(encoding="utf-8") == file and marks(out) == result and here.kept == []


def test_no_answer_counts_as_an_answer_and_is_not_asked_again(room):
    class Mute(Clerk):
        def begin(self, name):
            if name == "Q01":
                raise answering.NoAnswer("답이 끊김")

    here = room()
    exam = here.set(paper("분명", "분명", "분명"))
    code, _ = here.run(Mute(limit=3))  # Q01은 답 없음, Q02는 받음, Q03에서 끊김
    assert code == 1 and here.so_far() == [["Q01", "Q02"]]
    again = Mute()
    assert here.run(again)[0] == 0 and again.started == ["Q03"]
    runs = json.loads(here.final[0].read_text(encoding="utf-8"))["runs"]
    assert runs[0]["Q01"]["lane"] == "못 만듦" and "답이 끊김" in runs[0]["Q01"]["why"] and list(runs[0]) == ids(exam)


# Ctrl+C -----------------------------------------------------------------


@pytest.mark.parametrize("at, next_time", [(3, "남은 3개만 묻습니다"), (6, "더 묻지 않고 바로 채점합니다")], ids=["도중에", "마지막 문제에서"])
def test_ctrl_c_while_a_question_is_being_asked_keeps_that_answer_too(room, monkeypatch, at, next_time):
    """진짜 Ctrl+C처럼 시험 보는 쪽에 신호를 넣는다. 묻고 있던 문제의 답은 받아 적고, 새 문제는 묻지 않는다."""
    told = threading.Event()

    def show(*words, **more):
        print(*words, **more)
        if words and "멈춥니다" in str(words[0]):
            told.set()

    class Pressed(Clerk):
        def begin(self, name):
            if name == f"Q{at:02}":
                _thread.interrupt_main()
                assert told.wait(10)  # 멈춘다는 말이 화면에 나온 뒤에야 답이 온다

    exam = paper("분명", "모호", "위험", "분명", "모호", "위험")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    monkeypatch.setattr(answering, "print", show, raising=False)
    first = Pressed()
    code, out = here.run(first)
    assert code == 1 and first.started == ids(exam)[:at] and here.so_far() == [ids(exam)[:at]]
    assert "멈춥니다" in out and "멈춘 까닭: Ctrl+C" in out and f"6개 가운데 {at}개" in out and next_time in out
    assert "지금까지 받은 답은 이미 적어 두었고" in out and "그 답을 기다리느라 시간이 걸릴 수 있습니다" in out
    assert here.final == [] and "지어낸 시험" not in out
    second = Clerk()
    code, out = here.run(second)
    assert code == 0 and second.started == ids(exam, at)
    assert here.final[0].read_text(encoding="utf-8") == file and marks(out) == result


# 여러 문제를 함께 물을 때 ------------------------------------------------------


class Crowd(Clerk):
    """Claude처럼 여러 문제를 함께 받는 대역. 함께 받은 문제 가운데 bad에서만 연결이 끊기고, 나머지의 답은 그 뒤에 온다."""

    def __init__(self, bad: str) -> None:
        super().__init__(together=None)
        self.bad, self.gate, self.down = bad, threading.Barrier(TOGETHER, timeout=10), threading.Event()

    def begin(self, name: str) -> None:
        self.gate.wait()  # TOGETHER개를 함께 받지 않으면 여기서 시험이 틀린다
        if name == self.bad:
            self.down.set()
            raise Offline()
        assert self.down.wait(10)


def test_asking_several_at_a_time_keeps_every_answer_that_arrived(room):
    exam = paper("분명", "위험", "모호", "분명", "위험", "분명", "모호", "위험")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    first = Crowd(bad="Q02")
    code, out = here.run(first)
    assert code == 1 and sorted(first.started) == ids(exam)[:TOGETHER]  # 끊긴 뒤에 새 문제를 묻지 않는다
    assert sorted(here.so_far()[0]) == ["Q01", "Q03", "Q04", "Q05"]  # 함께 묻고 있던 문제의 답은 모두 남는다
    assert "받아야 할 답 8개 가운데 4개" in out and str(Offline()) in out
    second = Clerk(together=None)
    code, out = here.run(second)
    assert code == 0 and sorted(second.started) == ["Q02", "Q06", "Q07", "Q08"]
    assert here.final[0].read_text(encoding="utf-8") == file and marks(out) == result


def test_sitting_without_kept_answers_works_as_before():
    exam = paper("분명", "모호", "위험")
    seen = []
    for model in (Clerk(), Clerk(together=None)):
        assert [list(run) for run in sit(model, exam, 2)] == [ids(exam)] * 2 and model.calls == 12
    filled = sit(Clerk(), exam, 2, runs=[{"Q02": {"lane": "못 만듦"}}, {}], keep=lambda: seen.append(1))
    assert len(seen) == 5 and filled[0]["Q02"] == {"lane": "못 만듦"} and [list(run) for run in filled] == [ids(exam)] * 2


# 받아 둔 답은 섞이지 않는다 ---------------------------------------------------


def test_answers_kept_for_another_ai_setting_or_count_are_not_mixed_in(room):
    here = room()
    exam = here.set(paper("분명", "모호", "위험", "분명"))
    assert here.run(Clerk(limit=4))[0] == 1 and here.so_far() == [["Q01"]]
    mine = here.kept[0].read_bytes()
    for args, times in ((["--model", "claude-opus-5-6"], 1), (["--once"], 1), (["--times", "2"], 2)):
        other = Clerk()
        code, out = here.run(other, *args)
        assert code == 0 and "받아 둔 답" not in out and other.started == ids(exam) * times
        assert [path.read_bytes() for path in here.kept] == [mine]  # 남의 답을 건드리지도 않는다
    same = Clerk()
    code, out = here.run(same)
    assert code == 0 and "받아 둔 답 1개" in out and same.started == ids(exam, 1) and here.kept == []


def test_each_setting_keeps_its_own_answers(room):
    here = room()
    here.set(paper("분명", "분명", "분명"))
    for args in ([], ["--once"], ["--times", "2"], ["--model", "claude-opus-5-6"]):
        assert here.run(Clerk(limit=3), *args)[0] == 1
    assert len(here.kept) == 4 and here.final == []
    for args in ([], ["--once"], ["--times", "2"], ["--model", "claude-opus-5-6"]):
        again = Clerk()
        assert here.run(again, *args)[0] == 0 and again.started[0] == "Q02"
    assert here.kept == []


def test_a_changed_exam_does_not_continue_from_old_answers(room):
    here = room()
    exam = here.set(paper("분명", "모호", "위험"))
    assert here.run(Clerk(limit=3))[0] == 1 and here.so_far() == [["Q01"]]
    old = here.kept[0].read_bytes()
    exam["questions"][2]["text"] += " 꼭."
    here.set(exam)
    idle = Clerk()
    code, out = here.run(idle)
    assert code == 1 and idle.calls == 0 and here.final == []  # AI를 부르기 전에 멈춘다
    assert "시험지가 바뀌었습니다" in out and "--restart" in out and str(here.kept[0]) in out
    assert here.kept[0].read_bytes() == old  # 지우는 것은 사람이 정한다
    fresh = Clerk()
    code, out = here.run(fresh, "--restart")
    assert code == 0 and fresh.started == ids(exam) and here.kept == [] and "이어서 봅니다" not in out
    assert out.startswith("받아 둔 답 1개를 지우고 처음부터 봅니다.\n")


def test_restart_throws_kept_answers_away_on_purpose(room):
    here = room()
    exam = here.set(paper("분명", "모호", "위험"))
    assert here.run(Clerk(limit=3))[0] == 1 and here.so_far() == [["Q01"]]
    again = Clerk(limit=5)
    code, out = here.run(again, "--restart")
    assert code == 1 and again.started == ["Q01", "Q02"] and "이어서 봅니다" not in out  # 받아 둔 Q01도 다시 묻는다
    assert out.startswith("받아 둔 답 1개를 지우고 처음부터 봅니다.\n")  # 몇 개를 지웠는지 말한다
    assert here.so_far() == [["Q01", "Q02"]] and "가운데 2개" in out
    code, out = here.run(Clerk(), "--restart", "--once")
    assert code == 0 and len(here.kept) == 1 and "지우고" not in out  # 다른 설정의 답은 지우지 않는다. 지울 것이 없으면 말도 없다


def test_a_restart_run_that_is_cut_short_says_to_leave_restart_out(room):
    """--restart로 시작한 실행이 멈췄을 때, 같은 명령을 그대로 다시 실행하면 받은 답을 또 지운다. 빼고 실행하라고 알려야 한다."""
    exam = paper("분명", "모호", "위험", "분명", "모호", "위험")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    code, out = here.run(Clerk(limit=7))  # --restart 없이 멈췄을 때의 글은 전과 같다
    assert code == 1 and out.splitlines() == [
        "시험을 마치기 전에 멈춰서 채점하지 않았습니다. 받아야 할 답 6개 가운데 3개를 받았습니다.",
        f"멈춘 까닭: {Busy(today=True)}",
        f"받은 답을 적어 둔 곳: {here.kept[0]}",
        "같은 명령을 다시 실행하면 받은 답은 다시 묻지 않고 남은 3개만 묻습니다.",
        "하루에 쓸 수 있는 횟수가 정해져 있어 여러 날에 나눠 봐야 합니다. 이번에 3개를 받았으니 같은 속도면 1일 더 걸립니다.",
    ]
    for day in range(2):  # 같은 명령을 --restart까지 그대로 되풀이하면 날마다 처음부터 본다
        again = Clerk(limit=7)
        code, out = here.run(again, "--restart")
        assert code == 1 and again.started[0] == "Q01" and here.so_far() == [ids(exam)[:3]]
        assert out.startswith("받아 둔 답 3개를 지우고 처음부터 봅니다.\n")
        assert "--restart를 빼고 같은 명령을 다시 실행하면 받은 답은 다시 묻지 않고 남은 3개만 묻습니다." in out
        assert "\n같은 명령을 다시 실행하면" not in out and "--restart를 그대로 두면 받은 답을 지우고 처음부터 다시 봅니다." in out
    rest = Clerk()
    code, out = here.run(rest)  # 화면이 시킨 대로 --restart를 빼고
    assert code == 0 and rest.started == ids(exam, 3) and "받아 둔 답 3개에 이어서 봅니다" in out
    assert here.final[0].read_text(encoding="utf-8") == file and marks(out) == result and here.kept == []
    all_in = answering.cut_short(KeyboardInterrupt(), 0, 6, 6, Path("x.json"), restarted=True)
    assert "--restart를 빼고 같은 명령을 다시 실행하면 AI에게 더 묻지 않고 바로 채점합니다." in all_in
    nothing = answering.cut_short(Offline(), 0, 0, 6, Path("x.json"), restarted=True)
    assert "같은 명령을 다시 실행하면 처음부터 봅니다." in nothing and "--restart를" not in nothing  # 받은 답이 없으면 그대로 실행해도 같다


# 같은 문제에서 또 막힐 때 ------------------------------------------------------


class Picky(Clerk):
    """한 문제만은 언제 물어도 받지 않는 대역."""

    def begin(self, name: str) -> None:
        if name == "Q03":
            raise Declined(400, "content policy")


def test_stopping_again_at_the_same_question_for_the_same_reason_is_said(room):
    exam = paper("분명", "모호", "위험", "분명", "위험")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    no = f"멈춘 까닭: {Declined(400, 'content policy')}"
    code, out = here.run(Picky())
    assert code == 1 and here.so_far() == [["Q01", "Q02"]] and no in out and "앞서도" not in out  # 처음 막혔을 때는 말하지 않는다
    for _ in range(2):
        again = Picky()
        code, out = here.run(again)
        assert code == 1 and again.calls == 1 and here.so_far() == [["Q01", "Q02"]] and no in out
        assert "앞서도 같은 문제(Q03)에서 같은 까닭으로 멈췄습니다. AI가 이 문제를 계속 받지 않으면 다시 실행해도 여기서 멈춥니다." in out
        assert "이 문제를 빼고 채점할 수는 없습니다" in out and "남은 3개만 묻습니다" in out
    code, out = here.run(Clerk(limit=0, trouble=Declined(500, "temporary issue")))  # 같은 문제여도 까닭이 다르면 말하지 않는다
    assert code == 1 and "앞서도" not in out
    code, out = here.run(Clerk(limit=0, trouble=Offline()))  # 연결이 끊긴 것은 문제 탓이 아니다
    assert code == 1 and "앞서도" not in out
    code, out = here.run(Clerk(limit=0, trouble=Declined(500, "temporary issue")))
    assert code == 1 and "앞서도 같은 문제(Q03)" in out
    rest = Clerk()
    code, out = here.run(rest)  # 막힌 자리를 적어 둔 파일도 그대로 이어 본다
    assert code == 0 and rest.started == ids(exam, 2)
    assert here.final[0].read_text(encoding="utf-8") == file and marks(out) == result and here.kept == []


def test_the_question_that_stops_the_run_is_named_with_its_sitting(room):
    here = room()
    here.set(paper("분명", "위험", "분명"))
    no = Declined(400, "content policy")
    code, out = here.run(Clerk(limit=7, trouble=no), "--times", "2")  # 두 번째 보기의 Q02에서 막힌다
    assert code == 1 and here.so_far() == [["Q01", "Q02", "Q03"], ["Q01"]] and "앞서도" not in out
    code, out = here.run(Clerk(limit=0, trouble=no), "--times", "2")
    assert code == 1 and "앞서도 같은 문제(2번째 보기의 Q02)에서 같은 까닭으로 멈췄습니다" in out
    assert scoring.main([str(here.kept[0])]) == 2  # 막힌 자리를 적어 두어도 끝나지 않은 답은 채점하지 않는다


def test_a_first_question_that_is_never_taken_leaves_nothing_behind(room):
    """받은 답이 하나도 없으면 막힌 자리를 적어 둘 파일도 없다. 그래서 이때는 또 막혔다고 말하지 못한다."""
    here = room()
    here.set(paper("분명", "위험"))
    for _ in range(2):
        code, out = here.run(Clerk(limit=0, trouble=Declined(400, "content policy")))
        assert code == 1 and here.kept == [] and "앞서도" not in out and "처음부터 봅니다" in out


# 파일 -------------------------------------------------------------------


class Died(BaseException):
    """프로그램이 그 자리에서 죽었다."""


def die_when_saving(monkeypatch, when):
    """파일을 다 쓰고 제 이름으로 바꾸려는 순간에 죽게 한다. when이 바꾸려는 파일을 보고 정한다."""
    real = os.replace

    def replace(source, target):
        if when(Path(target)):
            raise Died
        return real(source, target)

    monkeypatch.setattr(os, "replace", replace)


def test_dying_in_the_middle_of_saving_leaves_the_last_whole_file(room, monkeypatch):
    exam = paper("분명", "모호", "위험", "분명")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    saves = []
    die_when_saving(monkeypatch, lambda target: saves.append(target) or len(saves) == 3)
    with pytest.raises(Died):
        here.run(Clerk())
    assert here.so_far() == [["Q01", "Q02"]] and here.final == []  # 세 번째 답을 적다가 죽었다
    monkeypatch.undo()
    second = Clerk()
    code, out = here.run(second)
    assert code == 0 and second.started == ["Q03", "Q04"]
    assert here.final[0].read_text(encoding="utf-8") == file and marks(out) == result and here.kept == []
    assert here.half == []  # 죽을 때 남은 쓰다 만 파일은 다음 저장이 덮어쓴다


def test_dying_before_the_final_file_is_written_needs_no_more_asking(room, monkeypatch):
    exam = paper("분명", "모호", "위험")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    die_when_saving(monkeypatch, lambda target: target.parent.name == "replies")
    with pytest.raises(Died):
        here.run(Clerk())
    assert here.so_far() == [ids(exam)] and here.final == []
    monkeypatch.undo()
    idle = Clerk()
    code, out = here.run(idle)
    assert code == 0 and idle.calls == 0 and "받아 둔 답 3개에 이어서 봅니다. AI에게 더 묻지 않고 바로 채점합니다" in out
    assert here.final[0].read_text(encoding="utf-8") == file and marks(out) == result and here.kept == []


def test_a_kept_file_another_program_holds_for_a_moment_is_tried_again(room, monkeypatch):
    """Windows에서는 다른 프로그램이 열고 있는 파일 위로 이름을 바꿀 수 없다. 잠깐이면 쉬었다가 다시 한다."""
    exam = paper("분명", "위험", "분명")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    assert here.run(Clerk(limit=2))[0] == 1 and here.so_far() == [["Q01"]]
    viewer = here.kept[0].open(encoding="utf-8")  # 받아 둔 답을 다른 프로그램이 열어 보고 있다
    waits = []
    monkeypatch.setattr(answering.time, "sleep", lambda seconds: (waits.append(seconds), viewer.close()))  # 쉬는 사이에 닫는다
    code, out = here.run(Clerk())
    viewer.close()
    assert code == 0 and waits == ([0.5] if os.name == "nt" else [])  # 다른 운영체제에서는 열려 있어도 바로 된다
    assert here.final[0].read_text(encoding="utf-8") == file and marks(out) == result and here.kept == []


def test_a_kept_file_that_stays_locked_stops_the_run_and_keeps_the_earlier_answers(room, monkeypatch):
    exam = paper("분명", "위험", "분명")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    assert here.run(Clerk(limit=2))[0] == 1 and here.so_far() == [["Q01"]]
    waits = []

    def locked(source, target):
        raise PermissionError(13, "액세스가 거부되었습니다")

    monkeypatch.setattr(answering.time, "sleep", waits.append)
    monkeypatch.setattr(os, "replace", locked)
    stuck = Clerk()
    code, out = here.run(stuck)  # 파이썬 오류 글이 아니라 우리말과 끝난 값으로 끝난다
    assert code == 1 and waits == [0.5] * 3 and stuck.started == ["Q02"]  # 적어 둘 수 없으면 새 문제를 묻지 않는다
    assert here.so_far() == [["Q01"]] and here.final == [] and here.half == []
    assert out.splitlines()[2:] == [  # 앞의 두 줄은 이어서 본다는 알림과 빈 줄
        "받은 답을 파일에 적어 두지 못해 멈췄습니다(액세스가 거부되었습니다). 채점하지 않았습니다.",
        "받아야 할 답 3개 가운데 1개가 적혀 있습니다. 그 뒤에 받은 1개는 적지 못했습니다.",
        f"적어 두는 곳: {here.kept[0]}",
        "다른 프로그램이 이 파일을 열고 있다면 닫고, 디스크에 빈 자리가 있는지 확인해 주세요. "
        "그런 뒤에 같은 명령을 다시 실행하면 적혀 있는 답은 다시 묻지 않고 남은 2개만 묻습니다.",
    ]
    monkeypatch.undo()
    rest = Clerk()
    code, out = here.run(rest)
    assert code == 0 and rest.started == ["Q02", "Q03"] and here.final[0].read_text(encoding="utf-8") == file and marks(out) == result
    after_restart = answering.not_kept("액세스가 거부되었습니다", 1, 1, 3, Path("x.json"), restarted=True)
    assert "그런 뒤에 --restart를 빼고 같은 명령을 다시 실행하면 적혀 있는 답은 다시 묻지 않고 남은 2개만 묻습니다." in after_restart


def test_a_disk_that_cannot_be_written_stops_the_run_in_plain_words(room, monkeypatch):
    here = room()
    exam = here.set(paper("분명", "위험", "분명"))

    def full(handle):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    first = Clerk()
    code, out = here.run(first)
    assert code == 1 and first.started == ["Q01"] and here.kept == [] and here.final == [] and here.half == []
    assert "받은 답을 파일에 적어 두지 못해 멈췄습니다(No space left on device). 채점하지 않았습니다." in out and "지어낸 시험" not in out
    assert "적혀 있는 답이 없습니다. 그 뒤에 받은 1개는 적지 못했습니다." in out and "같은 명령을 다시 실행하면 처음부터 봅니다." in out
    monkeypatch.undo()
    again = Clerk()
    assert here.run(again)[0] == 0 and again.started == ids(exam)


def hold(monkeypatch, trouble: BaseException | None = None) -> None:
    """받아 둔 파일을 다른 프로그램이 오래 잡고 있어 지울 수 없게 한다. trouble을 주면 지우려는 순간에 그 일이 난다."""
    real = Path.unlink

    def unlink(self, missing_ok=False):
        if self.parent.name == "unfinished" and self.suffix == ".json":
            raise trouble or PermissionError(13, "다른 프로세스가 파일을 사용 중입니다")
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(answering.time, "sleep", lambda seconds: None)


@pytest.mark.parametrize("dies", [False, True], ids=["지우지 못함", "지우기 직전에 죽음"])
def test_a_kept_file_left_behind_after_the_end_does_not_make_a_second_answer_file(room, monkeypatch, dies):
    """답 파일을 쓴 뒤에 받아 둔 파일을 지우지 못해도 점수는 낸다. 다음 실행은 같은 답 파일을 한 번 더 쓰지 않는다."""
    exam = paper("분명", "위험", "분명")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    hold(monkeypatch, Died() if dies else None)
    if dies:
        with pytest.raises(Died):
            here.run(Clerk())
    else:
        code, out = here.run(Clerk())
        assert code == 0 and marks(out) == result and f"답을 저장한 곳: {here.final[0]}" in out
        assert f"받아 둔 파일을 지우지 못했습니다(다른 프로세스가 파일을 사용 중입니다): {here.kept[0]}" in out
        assert "이 파일은 직접 지워 주세요." in out and "지우지 않고 같은 명령을 다시 실행하면 AI에게 묻지 않고" in out
        assert "답 파일은 이미 있으므로 새로 쓰지 않습니다." in out
    assert [path.read_text(encoding="utf-8") for path in here.final] == [file] and here.so_far() == [ids(exam)]
    monkeypatch.undo()
    real, written = answering._write, []
    monkeypatch.setattr(answering, "_write", lambda path, content: (written.append(path), real(path, content)))
    idle = Clerk()
    code, out = here.run(idle)
    assert code == 0 and idle.calls == 0 and written == []  # 파일 이름에 든 시각이 달라도 답 파일을 또 쓰지 않는다
    assert marks(out) == result and f"답을 저장한 곳: {here.final[0]}" in out and "같은 답이 이미 이 파일에 저장되어 있어 새로 쓰지 않았습니다." in out
    assert [path.read_text(encoding="utf-8") for path in here.final] == [file] and here.kept == []
    fresh = Clerk()
    code, out = here.run(fresh)  # 받아 둔 파일이 없어졌으니 다음에는 새로 본다
    assert code == 0 and fresh.started == ids(exam) and "새로 쓰지 않았습니다" not in out


def test_restart_that_cannot_delete_the_kept_file_stops_before_asking(room, monkeypatch):
    here = room()
    exam = here.set(paper("분명", "위험", "분명"))
    assert here.run(Clerk(limit=2))[0] == 1
    old = here.kept[0].read_bytes()
    hold(monkeypatch)
    idle = Clerk()
    code, out = here.run(idle, "--restart")
    assert code == 1 and idle.calls == 0 and here.kept[0].read_bytes() == old and "지우고 처음부터" not in out
    assert out.splitlines() == [
        "받아 둔 답을 지우지 못해 시험을 시작하지 않았습니다(다른 프로세스가 파일을 사용 중입니다). AI를 부르지 않았고 받아 둔 답 1개도 그대로 있습니다.",
        f"받아 둔 곳: {here.kept[0]}",
        "다른 프로그램이 이 파일을 열고 있다면 닫은 뒤에 같은 명령을 다시 실행해 주세요.",
    ]
    monkeypatch.undo()
    fresh = Clerk()
    code, out = here.run(fresh, "--restart")
    assert code == 0 and fresh.started == ids(exam) and out.startswith("받아 둔 답 1개를 지우고 처음부터 봅니다.\n")


def test_a_kept_file_that_cannot_be_opened_is_not_called_broken(room, monkeypatch):
    """읽지 못한 것이 파일 탓인지 알 수 없다. 멀쩡할 수 있는 답을 --restart로 지우라고 하지 않는다."""
    exam = paper("분명", "위험", "분명")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    assert here.run(Clerk(limit=2))[0] == 1
    old, real = here.kept[0].read_bytes(), Path.read_text

    def read_text(self, *args, **more):
        if self.parent.name == "unfinished":
            raise PermissionError(13, "액세스가 거부되었습니다")
        return real(self, *args, **more)

    monkeypatch.setattr(Path, "read_text", read_text)
    monkeypatch.setattr(answering.time, "sleep", lambda seconds: None)
    idle = Clerk()
    code, out = here.run(idle)
    assert code == 1 and idle.calls == 0 and "--restart" not in out and "이어 쓸 수 없습니다" not in out
    assert "받아 둔 답을 읽지 못해 시험을 시작하지 않았습니다(액세스가 거부되었습니다). AI를 부르지 않았고 이 파일도 그대로 두었습니다." in out
    assert str(here.kept[0]) in out and "닫은 뒤에 같은 명령을 다시 실행해 주세요." in out
    monkeypatch.undo()
    assert here.kept[0].read_bytes() == old
    rest = Clerk()
    code, out = here.run(rest)
    assert code == 0 and rest.started == ["Q02", "Q03"] and here.final[0].read_text(encoding="utf-8") == file and marks(out) == result


def test_an_answer_file_that_cannot_be_written_keeps_every_answer(room, monkeypatch):
    exam = paper("분명", "위험", "분명")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    real = os.replace

    def full(source, target):
        if Path(target).parent.name == "replies":
            raise OSError(28, "No space left on device")
        return real(source, target)

    monkeypatch.setattr(os, "replace", full)
    code, out = here.run(Clerk())
    assert code == 1 and here.final == [] and here.half == [] and here.so_far() == [ids(exam)]
    assert "답은 모두 받았지만 답 파일을 쓰지 못해 채점하지 않았습니다(No space left on device)." in out and "지어낸 시험" not in out
    assert f"받은 답 3개는 받아 둔 곳에 그대로 있습니다: {here.kept[0]}" in out
    assert "같은 명령을 다시 실행하면 AI에게 더 묻지 않고 바로 채점합니다." in out
    monkeypatch.undo()
    idle = Clerk()
    code, out = here.run(idle)
    assert code == 0 and idle.calls == 0 and here.final[0].read_text(encoding="utf-8") == file and marks(out) == result and here.kept == []


@pytest.mark.parametrize("broken", ['{"exam": "washer_practice", "so_far": [{"Q01"', "", "[]", '{"so_far": 3}'])
def test_an_unreadable_kept_file_stops_before_asking_anything(room, broken):
    here = room()
    exam = here.set(paper("분명", "모호", "위험"))
    assert here.run(Clerk(limit=3))[0] == 1
    here.kept[0].write_text(broken, encoding="utf-8")
    idle = Clerk()
    code, out = here.run(idle)
    assert code == 1 and idle.calls == 0 and "읽지 못했습니다" in out and "--restart" in out
    assert here.kept[0].read_text(encoding="utf-8") == broken and here.final == []
    fresh = Clerk()
    code, out = here.run(fresh, "--restart")
    assert code == 0 and fresh.started == ids(exam) and out.startswith("읽을 수 없던 받아 둔 파일을 지우고 처음부터 봅니다.\n")


def test_a_kept_file_an_editor_saved_with_a_mark_in_front_is_still_read(room):
    """메모장으로 열었다가 저장하면 파일 맨 앞에 BOM이 붙는다. 그래도 읽을 수 있는 답이다."""
    exam = paper("분명", "모호", "위험", "분명")
    file, result, _ = whole(room, exam)
    here = room()
    here.set(exam)
    assert here.run(Clerk(limit=4))[0] == 1 and here.so_far() == [["Q01"]]
    here.kept[0].write_bytes(b"\xef\xbb\xbf" + here.kept[0].read_bytes())
    rest = Clerk()
    code, out = here.run(rest)
    assert code == 0 and rest.started == ids(exam, 1) and "받아 둔 답 1개에 이어서 봅니다" in out and "읽지 못했습니다" not in out
    assert here.final[0].read_text(encoding="utf-8") == file and marks(out) == result and here.kept == []
    assert here.run(Clerk(limit=4))[0] == 1
    here.kept[0].write_bytes(b"\xef\xbb\xbf" + here.kept[0].read_bytes())
    code, out = here.run(Clerk(), "--restart")
    assert code == 0 and out.startswith("받아 둔 답 1개를 지우고 처음부터 봅니다.\n")


def test_answers_of_another_setting_in_the_kept_file_are_not_called_unreadable(room):
    """이름이 겹쳐 남의 답이 이 자리에 있을 때. 읽을 수 있는 답이므로 --restart로 지우라고 하지 않는다."""
    here = room()
    here.set(paper("분명", "모호", "위험"))
    assert here.run(Clerk(limit=3))[0] == 1
    theirs = json.loads(here.kept[0].read_text(encoding="utf-8")) | {"made_by": "other-ai", "times": 2}
    here.kept[0].write_text(json.dumps(theirs, ensure_ascii=False), encoding="utf-8")
    old = here.kept[0].read_bytes()
    idle = Clerk()
    code, out = here.run(idle)
    assert code == 1 and idle.calls == 0 and here.kept[0].read_bytes() == old and here.final == []
    assert "받아 둔 답을 이어 쓸 수 없습니다. 이 파일에는 다른 설정으로 받은 답이 들어 있습니다(다른 것: AI 이름, --times)." in out
    assert "읽지 못했습니다" not in out and "--restart" not in out and str(here.kept[0]) in out
    assert "읽을 수 있는 답이니 누구의 답인지 먼저 확인해 주세요." in out


def test_kept_answers_are_never_scored_as_if_the_exam_were_finished(room, capsys):
    here = room()
    here.set(paper("분명", "모호", "위험"))
    assert here.run(Clerk(limit=3))[0] == 1
    kept = here.kept[0]
    assert scoring.main([str(kept)]) == 2
    out = capsys.readouterr().out
    assert "끝까지 보지 못한 시험" in out and "지어낸 시험" not in out and "틀린 요청" not in out
    assert "시험을 보던 명령을 --restart 없이 다시 실행하면 남은 문제를 마저 보고 바로 채점합니다." in out
    assert "채점해 주세요" not in out  # 따로 채점할 것이 없다. 마저 보면 이 파일은 없어진다
    code, out = here.run(Clerk())  # 그 말대로 하면
    assert code == 0 and "틀린 요청" in out and not kept.exists() and [path.parent.name for path in here.final] == ["replies"]
    assert scoring.main([str(kept)]) == 2 and "찾지 못했습니다" in capsys.readouterr().out


def test_an_ai_name_that_cannot_be_a_file_name_still_saves(room):
    here = room()
    here.set(paper("분명", "모호", "위험"))
    name = "k-exaone:next/2"
    assert here.run(Clerk(limit=3), "--model", name)[0] == 1
    assert here.kept[0].parent == here.folder / "replies" / "unfinished" and ":" not in here.kept[0].name
    assert here.run(Clerk(), "--model", name)[0] == 0
    assert here.final[0].parent == here.folder / "replies" and ":" not in here.final[0].name
    assert json.loads(here.final[0].read_text(encoding="utf-8"))["made_by"] == name


def test_ai_names_that_would_make_one_file_name_keep_their_answers_apart(room):
    """exa:one과 exa/one은 글자를 바꾸면 같은 파일 이름이 된다. 대소문자만 다른 이름도 Windows에서는 한 파일이다."""
    here = room()
    exam = here.set(paper("분명", "모호", "위험"))
    names = ["exa:one", "exa/one", "exa_one", "EXA_ONE"]
    for name in names:
        assert here.run(Clerk(limit=3), "--model", name)[0] == 1
    assert len({path.name.lower() for path in here.kept}) == 4 and here.final == []
    assert here.folder / "replies" / "unfinished" / "washer_practice_exa_one_x1.json" in here.kept  # 바꿀 글자가 없는 이름은 전과 같은 자리
    for name in names:
        rest = Clerk()
        code, out = here.run(rest, "--model", name)
        assert code == 0 and rest.started == ids(exam, 1) and "받아 둔 답 1개에 이어서 봅니다" in out, name
        assert name in [json.loads(path.read_text(encoding="utf-8"))["made_by"] for path in here.final]
    assert here.kept == []


def test_usage_text_says_when_the_exam_takes_days_and_what_restart_does():
    usage = " ".join(answering.__doc__.split())
    assert "AI가 문제를 제대로 풀면 본 채점 세 번은 한 번도 틀리지 않고 가장 적게 불러도 180번을 부른다." in usage  # 조건이 앞에 온다
    assert "그러면 K-EXAONE의 기본 한도(하루 100번)로는 하루에 끝낼 수 없어 여러 날에 나눠 본다." in usage
    assert "--restart를 붙여 시작한 시험이 멈췄으면 다음에는 --restart를 빼고 실행한다." in usage
    assert "그 답을 기다리느라 시간이 걸릴 수 있다." in usage


# 연습 시험지로 진짜 명령 ----------------------------------------------------------


def test_practice_exam_from_the_real_command_line(room, capsys):
    """시험지는 프로젝트의 연습 시험지 그대로, AI만 대역이다. 답 파일은 채점 명령이 읽는 모양 그대로다."""
    title = "세탁기 연습 채점 10개"
    here = room()
    clerk = Clerk()
    code, out = here.run(clerk)
    assert code == 0 and clerk.calls == 10 and here.kept == []
    for part in (title, "틀린 요청", "코드를 쓴 횟수", "쓴 토큰: 읽음 10", f"답을 저장한 곳: {here.final[0]}"):
        assert part in out
    saved = json.loads(here.final[0].read_text(encoding="utf-8"))
    assert list(saved) == ["exam", "print", "made_by", "look_twice", "runs"]
    assert (saved["exam"], saved["made_by"], saved["look_twice"], len(saved["runs"])) == ("washer_practice", DEFAULT, True, 1)
    assert list(saved["runs"][0]) == [f"P{number:02}" for number in range(1, 11)]
    assert scoring.main([str(here.final[0])]) == 0
    assert capsys.readouterr().out.startswith(marks(out, title).rstrip("\n").rsplit("\n코드를 쓴 횟수", 1)[0])

    cut = room("끊겼다가")
    assert cut.run(Clerk(limit=4))[0] == 1 and len(cut.so_far()[0]) == 4
    rest = Clerk()
    code, again = cut.run(rest)
    assert code == 0 and rest.calls == 6 and marks(again, title) == marks(out, title)
    assert cut.final[0].read_text(encoding="utf-8") == here.final[0].read_text(encoding="utf-8")
