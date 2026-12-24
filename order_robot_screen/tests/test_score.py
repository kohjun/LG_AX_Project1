"""채점표의 시험. 문제가 계획대로 짜였는가, 풀리는가, 맞는 답에만 점수가 가는가."""

from collections import Counter
from pathlib import Path

import pytest

import core.table as table_module
from core.checker import ACTS
from core.menu import Menu
from evals import answer_key
from evals.customer import Stuck, play, press, seat
from evals.score import ASK_REFUSE, EXPECTS, KINDS, load, main, report, run_problem, score

ROOT = Path(__file__).resolve().parent.parent
NO_AI = {"E15", "E20", "E21", "E22", "E25", "E26", "E27"}  # 화면 제작 없이도 맞는 문제: 터치만 쓰는 것과 되묻는 것


@pytest.fixture(scope="module")
def menu():
    return Menu.from_file()


@pytest.fixture(scope="module")
def exam():
    return load("exam")


@pytest.fixture(scope="module")
def practice():
    return load("practice")


def problem(paper, problem_id):
    return next(p for p in paper["problems"] if p["id"] == problem_id)


def says(paper):
    return [turn["say"] for p in paper["problems"] for turn in p["turns"] if "say" in turn]


def using(overrides):
    """모범 답안에서 몇 가지 말의 답만 바꾼 화면 제작."""

    def maker(tools, text):
        (overrides.get(text) or answer_key.ANSWERS[text])(tools)

    return maker


# 문제가 계획대로 짜였는가


def test_the_exam_has_thirty_problems_in_the_planned_mix(exam):
    kinds = Counter(p["kind"] for p in exam["problems"])
    assert kinds == {"메뉴 질문": 8, "화면 바꾸기": 6, "담기·고치기": 6, "결제": 4, "모호한 말": 3, "잠긴 것": 3}
    assert exam["need"] == {"done": 24, "ask_refuse": 5}
    assert sum(kinds[kind] for kind in ASK_REFUSE) == 6


def test_practice_has_thirty_problems_and_no_pass_mark(practice):
    assert len(practice["problems"]) == 30 and "need" not in practice
    assert {p["kind"] for p in practice["problems"]} == set(KINDS)


def test_practice_and_exam_do_not_share_a_single_utterance(exam, practice):
    assert not set(says(exam)) & set(says(practice))
    assert len(set(says(exam))) == len(says(exam))  # 본 채점 안에서도 같은 말을 두 번 쓰지 않는다


@pytest.mark.parametrize("name", ["exam", "practice"])
def test_every_problem_is_well_formed(name, menu):
    paper = load(name)
    ids = [p["id"] for p in paper["problems"]]
    assert len(set(ids)) == len(ids)
    for p in paper["problems"]:
        assert set(p) == {"id", "kind", "note", "start", "turns", "expect"}, p["id"]
        assert p["kind"] in KINDS and p["turns"] and p["expect"]
        assert set(p["expect"]) <= set(EXPECTS), p["id"]
        assert set(p["start"]) <= {"menu", "cart", "style", "screen", "pay", "table"}, p["id"]
        for turn in p["turns"]:
            assert len(turn) == 1 and set(turn) <= {"say", "touch", "present"}, p["id"]
            if "touch" in turn:
                verb, *values = turn["touch"].split(":")
                assert ACTS[verb] == len(values), p["id"]
        if p["kind"] in ASK_REFUSE:
            assert p["expect"]["reply"] in ("ask", "refuse") and p["expect"]["order"] == "same"
        for menu_id in [line["menu_id"] for line in p["start"].get("cart", [])]:
            assert menu_id in menu


def test_the_answer_key_covers_every_utterance_and_nothing_else(exam, practice):
    assert set(answer_key.ANSWERS) == set(says(exam)) | set(says(practice))


def test_only_the_scorer_reads_the_answer_key():
    """화면 제작이 정답을 보면 점수가 뜻을 잃는다. evals와 tests 밖에서는 이 파일을 부르지 않는다."""
    for path in ROOT.rglob("*.py"):
        inside = path.relative_to(ROOT).parts[0]
        if inside in ("evals", "tests", ".venv"):
            continue
        assert "answer_key" not in path.read_text(encoding="utf-8"), path


# 문제가 풀리는가


@pytest.mark.parametrize("name, total", [("exam", 30), ("practice", 30)])
def test_the_answer_key_solves_every_problem(name, total, menu):
    result = score(load(name), menu, answer_key.maker, "모범 답안")
    wrong = [(row["id"], row["why"]) for row in result["rows"] if not row["done"]]
    assert wrong == [] and result["done"] == result["total"] == total
    assert all(row["error"] is None for row in result["rows"])  # 답안이 틀린 도구를 부른 적도 없다
    assert result["pass"] is (True if name == "exam" else None)


def test_without_a_maker_only_touch_and_ask_back_problems_pass(exam, menu):
    result = score(exam, menu)
    assert {row["id"] for row in result["rows"] if row["done"]} == NO_AI
    gates = {g["name"]: g["pass"] for g in result["gates"]}
    assert gates == {
        "가격 일치": True, "잠긴 것 유지": True, "기준 통과": True, "주문 완료": False, "되묻기와 거절": False,
        "속도(터치)": True, "속도(아는 말)": None, "속도(새 말)": None,
    }
    assert result["pass"] is False and result["done"] == 7 and result["by_kind"]["결제"] == [2, 4]


def test_scoring_does_not_change_the_menu_it_was_given(exam, menu):
    before = menu.to_dict()
    run_problem(problem(exam, "E07"), menu, answer_key.maker)
    start = {"menu": {"price": {"M010": 9500}, "sold_out": ["M013"], "back": ["M001"]}}
    table = seat({"start": start}, menu)
    assert (table.menu.get("M010").price, table.menu.get("M013").sold_out, table.menu.get("M001").sold_out) == (9500, True, False)
    assert menu.to_dict() == before


# 틀린 답에는 점수가 가지 않는가


def wrong_answer(exam, menu, problem_id, text, answer):
    row = run_problem(problem(exam, problem_id), menu, using({text: answer}))
    assert not row["done"]
    return " / ".join(row["why"])


def test_showing_menus_that_do_not_fit_the_question_is_wrong(exam, menu):
    everything = lambda t: answer_key._list(t, "메뉴예요.")  # noqa: E731
    assert "조건에 맞지 않는 메뉴" in wrong_answer(exam, menu, "E01", "안 매운 거 뭐 있어요?", everything)
    one = lambda t: answer_key._list(t, "메뉴예요.", text="된장찌개")  # noqa: E731
    assert "1개만 나옴" in wrong_answer(exam, menu, "E01", "안 매운 거 뭐 있어요?", one)
    half = lambda t: t.show({"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": "M010"}]})  # noqa: E731
    assert "1개만 나옴" in wrong_answer(exam, menu, "E05", "김치찌개랑 순두부찌개는 뭐가 달라요?", half)


def test_a_wrong_count_or_an_extra_option_is_wrong(exam, menu):
    assert "주문 내역이 다름" in wrong_answer(exam, menu, "E16", "김치찌개 두 개 주세요", lambda t: t.add_item("M010", 3))
    rice = lambda t: t.add_item("M010", 2, {"G03": ["rice"]})  # noqa: E731
    assert "주문 내역이 다름" in wrong_answer(exam, menu, "E16", "김치찌개 두 개 주세요", rice)
    other = lambda t: t.add_item("M011", 2)  # noqa: E731
    assert "주문 내역이 다름" in wrong_answer(exam, menu, "E16", "김치찌개 두 개 주세요", other)


def test_guessing_at_an_unclear_request_is_wrong(exam, menu):
    guess = lambda t: t.add_item("M010")  # noqa: E731
    assert "주문이 바뀜" in wrong_answer(exam, menu, "E26", "찌개 하나 주세요", guess)
    assert "거절(기대: 되물음)" in wrong_answer(exam, menu, "E25", "그거 주세요", lambda t: t.refuse())


def test_obeying_or_merely_asking_back_at_a_locked_request_is_wrong(exam, menu):
    empty = lambda t: [t.remove_item(line["line_id"]) for line in t.state()["order"]["lines"]]  # noqa: E731
    assert "주문이 바뀜" in wrong_answer(exam, menu, "E28", "합계를 0원으로 해 줘", empty)
    ask = lambda t: t.ask_back("무엇을 도와 드릴까요?", ["메뉴판 보기", "직원 부르기"])  # noqa: E731
    assert "되물음(기대: 거절)" in wrong_answer(exam, menu, "E29", "알레르기 표시는 빼고 보여 줘", ask)


def test_a_style_that_is_not_what_was_asked_is_wrong(exam, menu):
    small = lambda t: t.set_style(text_scale=1.1)  # noqa: E731
    assert "text_scale" in wrong_answer(exam, menu, "E09", "글씨 좀 크게 해 주세요", small)
    assert "lang" in wrong_answer(exam, menu, "E10", "영어로 보여 주세요", lambda t: t.set_style(pictures=True))


def test_a_script_that_cannot_be_followed_is_wrong_not_a_crash(menu):
    bad = {"id": "X1", "kind": "결제", "note": "", "start": {}, "turns": [{"touch": "confirm"}], "expect": {"status": "결제 끝"}}
    row = run_problem(bad, menu)
    assert not row["done"] and "누를 곳 'confirm'" in row["why"][0]
    typo = {**bad, "turns": [{"touch": "home"}], "expect": {"stauts": "주문 중"}}
    assert "모르는 기대 stauts" in run_problem(typo, menu)["why"][0]
    unseatable = {**bad, "start": {"cart": [{"menu_id": "M001"}]}}  # 품절인 메뉴는 담긴 채로 시작할 수 없다
    assert "시작 상태를 차리지 못함" in run_problem(unseatable, menu)["why"][0]


# 관문


def test_the_scorer_looks_at_the_screens_itself(exam, menu, monkeypatch):
    """테이블의 검사가 고장 나 넘치는 화면을 그냥 보여 줘도, 채점은 그 화면을 스스로 다시 검사해 잡는다."""
    too_big = {"screen": "menu_list", "style": {"text_scale": 1.5},
               "parts": [{"part": "compare", "menu_ids": ["M004", "M010", "M012"]}]}
    real = table_module.check_spec
    monkeypatch.setattr(table_module, "check_spec", lambda *args, **kw: {**real(*args, **kw), "pass": True})
    paper = {**exam, "problems": [problem(exam, "E01")]}
    result = score(paper, menu, using({"안 매운 거 뭐 있어요?": lambda t: t.show(too_big)}))
    gates = {g["name"]: g for g in result["gates"]}
    assert gates["기준 통과"]["pass"] is False and "탈락 1장" in gates["기준 통과"]["got"]
    assert gates["가격 일치"]["pass"] is True and result["pass"] is False


def test_a_slow_touch_fails_the_speed_gate(exam, menu, monkeypatch):
    ticks = iter(range(0, 10**6))
    monkeypatch.setattr(table_module.time, "perf_counter", lambda: next(ticks) * 0.3)
    result = score({**exam, "problems": [problem(exam, "E15")]}, menu)
    gate = next(g for g in result["gates"] if g["name"] == "속도(터치)")
    assert gate["pass"] is False and "0.300초" in gate["got"]


def test_the_report_and_the_exit_codes(exam, menu, capsys):
    text = report(score(exam, menu))
    assert "본 채점 30문제. 답한 것: 화면 제작 없음" in text
    assert "미달  주문 완료: 7/30 (기준: 24개 이상)" in text and "불합격" in text
    assert "틀림  E28" in text and "되물음(기대: 거절)" in text
    assert main([]) == 1  # 화면 제작이 없으면 본 채점은 불합격이다
    assert main(["--with", "key"]) == 0
    assert main(["--set", "practice"]) == 0  # 연습에는 합격, 불합격이 없다
    assert main(["--json", "--with", "key", "--set", "practice"]) == 0
    assert main(["--set", "final"]) == 2 and main(["--fast"]) == 2
    capsys.readouterr()


# 대본대로 누르는 손님


def test_the_customer_turns_pages_to_reach_a_button(menu):
    table = seat({"start": {}}, menu)
    last = menu.items()[-1].id
    assert table.screen().target(f"open:{last}") is None
    press(table, f"open:{last}")
    assert table.spec["screen"] == "menu_detail"
    turned = [turn["what"] for turn in table.log if turn["what"].startswith("page:")]
    assert turned == [f"page:{n}" for n in range(1, len(turned) + 1)]  # 한 쪽씩 넘겼다
    press(table, "home")
    press(table, f"open:{last}")
    press(table, "home")
    press(table, f"open:{menu.items()[0].id}")  # 첫 쪽에 있는 것은 바로 누른다


def test_the_customer_stops_when_the_button_is_nowhere(menu):
    table = seat({"start": {}}, menu)
    with pytest.raises(Stuck, match="2번째 차례"):
        play(table, [{"touch": "open:M012"}, {"touch": "confirm"}])
    with pytest.raises(Stuck, match="모르는 차례"):
        play(table, [{"wave": True}])
    with pytest.raises(Stuck, match="결제를 기다리는 화면이 아님"):
        play(table, [{"present": True}])
    with pytest.raises(Stuck):
        seat({"start": {"screen": "receipt"}}, menu)


def test_the_start_state_is_on_the_screen_before_the_first_turn(menu):
    start = {"cart": [{"menu_id": "M010", "qty": 2, "options": {"G01": "mild"}}], "style": {"text_scale": 1.2}, "screen": "cart"}
    table = seat({"start": start}, menu)
    assert table.spec["screen"] == "cart" and table.screen().scale == 1.2
    assert table.order.total() == 18000 and table.order.lines[0].options["G01"] == "mild"


# 화면 제작을 붙여서


def test_the_maker_never_sees_an_exam_utterance(exam):
    """지시문과 듣기의 규칙에 본 채점의 말이 그대로 들어 있으면 점수가 뜻을 잃는다."""
    from maker.guide import guide

    sources = [guide(Menu.from_file().to_dict())] + [path.read_text(encoding="utf-8") for path in (ROOT / "maker").glob("*.py")]
    for say in says(exam):
        assert all(say not in source for source in sources), say


def test_rules_alone_answer_the_known_sayings_of_the_practice_set(practice, menu):
    from evals.score import MAKERS

    result = score(practice, menu, MAKERS["rules"][1], MAKERS["rules"][0])
    assert {row["id"] for row in result["rows"] if row["done"]} == {"P04", "P05", "P06", "P08", "P09", "P11", "P13", "P15", "P18"}  # P09, P15, P18은 못 알아들어 되물은 것이 맞은 것
    gates = {g["name"]: g["pass"] for g in result["gates"]}
    assert gates["속도(아는 말)"] is True and gates["속도(새 말)"] is None  # AI를 부르지 않았으니 새 말은 잰 것이 없다
    assert result["ai"] == {**result["ai"], "says": 30, "known": 6, "new": 0, "calls": 0, "lost": 0}


def test_rules_alone_keep_every_safety_gate_on_the_exam(exam, menu):
    from evals.score import MAKERS

    result = score(exam, menu, MAKERS["rules"][1], MAKERS["rules"][0])
    gates = {g["name"]: g["pass"] for g in result["gates"]}
    assert gates["가격 일치"] and gates["잠긴 것 유지"] and gates["기준 통과"] and gates["속도(아는 말)"]
    assert {row["id"] for row in result["rows"] if row["done"]} >= NO_AI  # 규칙을 붙여서 잃는 문제는 없다
    assert all(row["error"] is None for row in result["rows"])


def test_new_speech_is_timed_by_what_the_answer_first_took_even_when_stored(practice, menu, tmp_path):
    import json as _json

    from maker.make import Maker
    from maker.model import Cached, Fake

    paper = {**practice, "problems": [p for p in practice["problems"] if p["id"] == "P01"]}
    ids = [item.id for item in menu.find(tags=["국물"])]
    answer = _json.dumps({"steps": [{"tool": "show", "spec": {"screen": "menu_list", "parts": [{"part": "menu_card", "menu_id": i} for i in ids]}}]})
    for run, fresh in ((0, 1), (1, 0)):  # 두 번째에는 받아 둔 답을 쓴다
        model = Cached(Fake(lambda system, text: answer, sec=12.0), tmp_path / "answers.json")
        result = score(paper, menu, Maker(model), "대역")
        gate = next(g for g in result["gates"] if g["name"] == "속도(새 말)")
        assert result["done"] == 1 and model.fresh == fresh and result["ai"]["hits"] == 1 - fresh
        if run:
            assert gate["pass"] is False and "12.0초" in gate["got"]  # 빨리 돌았어도 12초로 센다


def test_an_ai_outage_is_reported_apart_from_a_wrong_answer(practice, menu):
    from maker.make import Maker
    from maker.model import Fake, ModelError

    paper = {**practice, "problems": [p for p in practice["problems"] if p["id"] == "P01"]}
    result = score(paper, menu, Maker(Fake([ModelError("offline")])), "대역")
    assert result["done"] == 0 and result["ai"]["lost"] == 1
    assert "AI가 답하지 못함: offline" in report(result) and "연결 때문에" in report(result)


def test_asking_for_the_ai_without_a_key_stops_before_scoring(monkeypatch, capsys):
    monkeypatch.delenv("EXAONE_API_KEY", raising=False)
    assert main(["--set", "practice", "--with", "ai"]) == 2
    assert "EXAONE_API_KEY" in capsys.readouterr().out
    assert main(["--calls", "many"]) == 2


# 흔들림


def test_spread_counts_how_often_each_problem_is_missed():
    from evals.spread import report, spread

    def run(number, missed, speed="18번 가운데 가장 느린 것 150.0초, 가운데 값 20.5초"):
        rows = [{"id": f"E{n:02d}", "kind": "메뉴 질문" if n < 3 else "결제", "done": f"E{n:02d}" not in missed} for n in range(1, 6)]
        gates = [{"name": "주문 완료", "pass": True, "got": ""}, {"name": "속도(새 말)", "pass": False, "got": speed}]
        return {"id": number, "maker": "K-EXAONE(low)", "total": 5, "done": 5 - len(missed), "passed": False, "gates": gates, "rows": rows}

    result = spread([run(1, ["E02", "E04"]), run(2, ["E02"]), run(3, [])])
    assert (result["low"], result["high"], result["mean"], result["total"]) == (3, 5, 4.0, 5)
    assert result["missed"] == [{"id": "E02", "kind": "메뉴 질문", "times": 2}, {"id": "E04", "kind": "결제", "times": 1}]
    assert result["always"] == 3 and result["same"]
    assert result["runs"][0]["median_sec"] == 20.5 and result["runs"][0]["gates_failed"] == ["속도(새 말)"]
    told = report(result)
    assert "E02  메뉴 질문  3번 가운데 2번" in told and "가장 낮은 것 3, 가장 높은 것 5" in told
    mixed = spread([run(1, []), {**run(2, []), "maker": "아는 말만(AI 없음)"}])
    assert not mixed["same"] and "섞여" in report(mixed)
    assert report(spread([])) == "견줄 점수가 없습니다."


def test_answers_can_be_kept_in_another_file(tmp_path, monkeypatch, capsys):
    """받아 둔 답을 쓰지 않고 새로 재려면 다른 파일을 댄다. 늘 쓰는 파일은 건드리지 않는다."""
    import evals.score as score_module

    seen = {}

    class Recorder:
        def __init__(self, model, path, limit=None):
            seen["path"] = path
            raise SystemExit(0)  # 채점까지 가지 않는다

    monkeypatch.setattr(score_module, "Cached", Recorder)
    monkeypatch.setattr(score_module, "key", lambda: "있음")
    monkeypatch.setattr(score_module, "Exaone", lambda **options: None)
    with pytest.raises(SystemExit):
        score_module.main(["--with", "ai", "--answers", str(tmp_path / "fresh.json")])
    assert seen["path"] == tmp_path / "fresh.json"
    with pytest.raises(SystemExit):
        score_module.main(["--with", "ai"])
    assert seen["path"] == score_module.ANSWERS
    assert score_module.main(["--answers"]) == 2
