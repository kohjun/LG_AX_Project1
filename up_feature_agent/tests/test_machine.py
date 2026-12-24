"""화면에 보이는 세탁기 시험. 버튼을 어떤 순서로 눌러도 화면과 가상 세탁기가 어긋나면 여기서 걸려야 한다."""

import json
from pathlib import Path

import pytest

from core import checker
from core.package import save
from core.setup import Refused, install, read_setup, rollback
from screen.machine import BUILT_IN, RINSES, SPINS, TEMPS, Machine

OFF = "전원 버튼을 먼저 눌러 주세요."
BUSY = "도는 중에는 바꿀 수 없어요. 끝날 때까지 기다리거나, 그만두려면 전원을 꺼 주세요."
HELD = "멈춰 둔 일이 있어 바꿀 수 없어요. 시작을 눌러 끝까지 돌리거나, 그만두려면 전원을 꺼 주세요."
GAVE_UP = "전원을 꺼서 하던 일을 그만뒀어요."
LOCKED = "도는 중이라 문이 잠겨 있어요. 멈춤을 누르면 열 수 있어요."
DOOR_OPEN = "문이 열려 있어요. 문을 닫고 시작을 눌러 주세요."
CHANGED = "설치한 뒤에 기능 파일이 바뀌어 돌리지 않았습니다."
UNSAFE_NOW = "지금의 안전 검사를 통과하지 못해 돌리지 않았습니다. 원하는 기능을 다시 말해 주세요."
UNREADABLE = "세탁기에 넣은 기능의 기록을 읽을 수 없습니다. 잠시 뒤에 다시 해 주세요."
STALE = "그 사이 세탁기의 기능이 바뀌었습니다. 지금 모습을 보고 다시 정해 주세요."
NONE_LEFT = "되돌렸어요. 이제 들어 있는 내 기능이 없어요."

SHORT = "def feature(washer):\n    washer.rinse(2)\n    washer.spin(800, 5)\n    washer.notify('끝')\n"
PATIENT = "def feature(washer):\n    washer.rinse(1)\n    washer.wait_minutes(30)\n    washer.spin(800, 5)\n    washer.notify('끝')\n"
HEAVY = "def feature(washer):\n    washer.spin(washer.load_kg() * 400, 5)\n"
NIGHT_SPIN = (Path(__file__).parent.parent / "features/night_spin.py").read_text(encoding="utf-8")

STANDARD = [(0, 60, "세탁 40도"), (60, 84, "헹굼 2번"), (84, 92, "탈수 1200")]  # 표준 코스가 하는 일
WAITING = [(0, 12, "헹굼 1번"), (12, 42, "기다림"), (42, 47, "탈수 800")]  # PATIENT가 하는 일
COURSES = [{"id": course.id, "title": course.title, "mine": False} for course in BUILT_IN]
MINUTES = [0, 1, 30, 59, 60, 61, 84, 91, 92]  # 처음, 일 도중, 일과 일 사이, 마지막 1분, 다 끝났지만 화면이 아직 모를 때


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "washer"


def put(home: Path, name: str, title: str, code: str = SHORT, **start) -> None:
    """고객이 승낙한 것처럼 꾸러미를 만들어 세탁기에 넣는다. start는 설치할 때 돌려 보는 장면."""
    scenes = [{"title": "끝까지 돈다", "start": start, "expect": {"state": "END"}}]
    install(home, save(home.parent / "made", name, title, code, scenes, "고객의 말"), read_setup(home).number)


def on(home: Path, **settings) -> Machine:
    return Machine(home, power=True, **settings)


def started(home: Path, **settings) -> Machine:
    machine = on(home, **settings)
    assert machine.press("start") == ""
    return machine


def paused(home: Path, minute: int | None = 30, **settings) -> Machine:
    machine = started(home, **settings)
    assert machine.press("start", minute) == ""
    return machine


def finished(home: Path, **settings) -> Machine:
    machine = started(home, **settings)
    machine.press("done")
    return machine


def own(home: Path, code: str = SHORT, **settings) -> Machine:
    """내 기능 하나를 넣고 그것을 고른, 켜진 세탁기."""
    put(home, "own", "내 탈수", code)
    machine = on(home, **settings)
    assert machine.press("mine") == ""
    return machine


def running(home: Path, code: str, **settings) -> Machine:
    machine = own(home, code, **settings)
    assert machine.press("start") == ""
    return machine


def vanished(home: Path) -> Machine:
    """고른 내 기능이 다른 곳에서 되돌려져 사라진 세탁기."""
    machine = own(home)
    rollback(home, read_setup(home).number)
    return machine


def unreadable(home: Path) -> Machine:
    """내 기능을 고른 뒤에 넣은 기능의 기록(setup.json)이 깨진 세탁기."""
    machine = own(home)
    (home / "setup.json").write_text("[{", encoding="utf-8")
    return machine


def files_of(home: Path) -> Path:
    """세탁기 안에 복사해 둔 내 기능의 파일이 있는 폴더."""
    (folder,) = (home / "features" / "own").iterdir()
    return folder


def shown(machine: Machine) -> dict | None:
    return machine.snapshot()["run"]


def panel(machine: Machine) -> dict:
    return machine.snapshot()["panel"]


def facts(machine: Machine, *names: str) -> tuple:
    return tuple(shown(machine)[name] for name in names)


def work(machine: Machine) -> list[tuple[int, int, str]]:
    return [(step.start, step.end, step.detail) for step in machine.run.washer.steps]


def state(machine: Machine) -> dict:
    """세탁기에 남은 것 전부. 거절한 뒤에는 이것이 그대로여야 한다."""
    return {**vars(machine), "screen": machine.snapshot()}


def ignored(machine: Machine, name: str, minute: int | None = None) -> str:
    """눌러도 아무것도 바뀌지 않았는지 보고, 고객에게 한 말을 돌려준다."""
    before = state(machine)
    said = machine.press(name, minute)
    assert state(machine) == before
    return said


def turn(machine: Machine, name: str, times: int) -> list[str]:
    """같은 버튼을 여러 번 눌러 그때마다 고른 코스를 모은다."""
    seen = []
    for _ in range(times):
        assert machine.press(name) == ""
        seen.append(panel(machine)["course"])
    return seen


# 전원


@pytest.mark.parametrize("name", ["start", "dial", "mine", "temp", "rinse", "spin"])
def test_nothing_but_power_works_while_off(home, name):
    assert ignored(Machine(home), name) == OFF


def test_power_turns_on_and_off_without_a_word(home):
    machine = Machine(home)
    assert (machine.press("power"), machine.power) == ("", True)
    assert (machine.press("power"), machine.power) == ("", False)


@pytest.mark.parametrize("name", ["drawer", "mic", "START", ""])
@pytest.mark.parametrize("ready", [Machine, on, started, paused])
def test_unknown_press_changes_nothing(home, ready, name):
    assert ignored(ready(home), name, 5) == ""


def test_power_off_mid_run_abandons_the_work(home):
    machine = started(home)
    assert machine.press("power", 30) == GAVE_UP
    assert (machine.power, machine.run, machine.busy()) == (False, None, False)
    assert ignored(machine, "done") == ""  # 화면이 뒤늦게 보낸 끝 소식


@pytest.mark.parametrize("minute", [None, 30])  # 화면은 멈춰 둔 동안 시각을 보내지 않는다
def test_power_off_while_paused_tells_the_work_was_abandoned(home, minute):
    machine = paused(home)
    assert machine.press("power", minute) == GAVE_UP
    assert (machine.power, machine.run, machine.busy()) == (False, None, False)


def test_power_off_mid_run_tells_so_even_when_no_minute_comes(home):
    assert started(home).press("power") == GAVE_UP


@pytest.mark.parametrize("ready", [on, finished])
def test_power_off_with_no_work_in_hand_says_nothing_whatever_minute_comes(home, ready):
    machine = ready(home)
    assert (machine.press("power", 30), machine.power) == ("", False)


def test_paused_run_does_not_survive_power_off_and_on(home):
    machine = paused(home)
    machine.press("power")
    machine.press("power")
    assert shown(machine) is None
    machine.press("start")
    assert facts(machine, "id", "version", "from", "playing") == (2, 1, 0, True)
    assert work(machine) == STANDARD


# 코스 고르기


def test_dial_goes_round_built_in_courses_then_own_features(home):
    put(home, "short-spin", "짧은 탈수")
    assert turn(on(home), "dial", 5) == ["delicate", "rinse-spin", "spin-only", "my:short-spin", "normal"]


def test_mine_without_own_features_explains(home):
    assert ignored(on(home), "mine") == "아직 만든 기능이 없어요. 채팅이나 마이크로 원하는 기능을 말해 주세요."


@pytest.mark.parametrize("count, seen", [(1, ["my:own-1", "my:own-1"]), (3, ["my:own-1", "my:own-2", "my:own-3", "my:own-1"])])
def test_mine_goes_round_own_features_only(home, count, seen):
    for number in range(1, count + 1):
        put(home, f"own-{number}", f"기능 {number}")
    assert turn(on(home, course="delicate"), "mine", len(seen)) == seen


def test_own_features_are_listed_after_built_in_courses(home):
    put(home, "short-spin", "짧은 탈수")
    assert [course["title"] for course in COURSES] == ["표준", "섬세", "헹굼+탈수", "탈수"]
    assert panel(on(home))["courses"] == [*COURSES, {"id": "my:short-spin", "title": "짧은 탈수", "mine": True}]


def test_vanished_feature_falls_back_to_standard(home):
    machine = vanished(home)
    assert (panel(machine)["course"], panel(machine)["values"]) == ("normal", "40℃  헹굼 2번  탈수 1200")
    assert machine.press("start") == ""
    assert (machine.run.title, work(machine)) == ("표준", STANDARD)


def test_dial_moves_on_from_the_standard_shown_for_a_vanished_feature(home):
    assert turn(vanished(home), "dial", 1) == ["delicate"]


def test_washer_still_runs_built_in_courses_when_the_record_cannot_be_read(home):
    machine = unreadable(home)
    assert (panel(machine)["course"], panel(machine)["courses"]) == ("normal", COURSES)
    assert turn(machine, "dial", 4) == ["delicate", "rinse-spin", "spin-only", "normal"]
    assert machine.press("start") == ""
    assert (machine.run.title, work(machine)) == ("표준", STANDARD)


def test_unreadable_record_is_explained_where_own_features_are_asked_for(home):
    machine = unreadable(home)
    assert ignored(machine, "mine") == UNREADABLE  # 만든 기능이 없다고 하면 거짓말이다
    before = state(machine)
    assert machine.undo() == UNREADABLE
    assert state(machine) == before


def test_own_feature_is_not_swapped_for_standard_when_the_record_cannot_be_read(home):
    machine = own(home)
    record = home / "setup.json"
    kept = record.read_bytes()
    record.write_text("[{", encoding="utf-8")
    assert ignored(machine, "start") == UNREADABLE  # 사라진 것이 아니라 읽지 못한 것이다. 탈수만 하려던 빨래를 40도로 빨면 안 된다
    assert not machine.busy()
    record.write_bytes(kept)  # 기록이 돌아오면 골라 둔 기능이 그대로 돈다
    assert machine.press("start") == ""
    assert machine.run.title == "내 탈수"


@pytest.mark.parametrize("course", BUILT_IN, ids=[course.id for course in BUILT_IN])
def test_chosen_built_in_course_starts_as_ever_when_the_record_cannot_be_read(home, course):
    put(home, "own", "내 탈수")
    (home / "setup.json").write_text("[{", encoding="utf-8")
    machine = on(home, course=course.id)
    assert machine.press("start") == ""
    assert (machine.run.title, shown(machine)["state"]) == (course.title, "END")


def test_paused_own_feature_goes_on_without_reading_the_record_again(home):
    machine = running(home, SHORT)
    machine.press("start", 10)
    (home / "setup.json").write_text("[{", encoding="utf-8")
    assert machine.press("start") == ""  # 하던 일은 이미 꺼내 둔 기능으로 마저 한다
    assert (work(machine), facts(machine, "state", "from")) == ([(0, 24, "헹굼 2번"), (24, 29, "탈수 800")], ("END", 10))


# 온도, 헹굼, 탈수


@pytest.mark.parametrize("name, steps", [("temp", TEMPS), ("rinse", RINSES), ("spin", SPINS)])
def test_value_button_goes_up_one_step_and_wraps(home, name, steps):
    machine = on(home, **{name: steps[0]})
    seen = []
    for _ in steps:
        assert machine.press(name) == ""
        seen.append(getattr(machine, name))
    assert seen == [*steps[1:], steps[0]]


@pytest.mark.parametrize("name, said, after", [("temp", 45, 60), ("temp", 21, 30), ("spin", 200, 400), ("spin", 1300, 1400)])
def test_value_said_between_steps_moves_to_the_next_step(home, name, said, after):
    machine = on(home, **{name: said})
    machine.press(name)
    assert getattr(machine, name) == after


@pytest.mark.parametrize(
    "course, values",
    [("normal", "40℃  헹굼 2번  탈수 1200"), ("delicate", "40℃  헹굼 2번  탈수 600"), ("rinse-spin", "헹굼 2번  탈수 1200"), ("spin-only", "탈수 1200")],
)
def test_panel_shows_only_the_values_the_course_uses(home, course, values):
    assert panel(on(home, course=course))["values"] == values


@pytest.mark.parametrize("course", [course.id for course in BUILT_IN])
@pytest.mark.parametrize("name", ["temp", "rinse", "spin"])
def test_value_button_changes_what_the_panel_shows_or_says_why_not(home, course, name):
    machine = on(home, course=course)
    for _ in range(7):  # 한 바퀴를 돌고도 한 번 더
        before = panel(machine)["values"]
        said = machine.press(name)
        assert (said == "") is (panel(machine)["values"] != before)


def test_every_spin_press_changes_what_delicate_shows(home):
    machine = on(home, course="delicate", spin=400)
    seen = [panel(machine)["values"]]
    for _ in SPINS:
        assert machine.press("spin") == ""
        seen.append(panel(machine)["values"])
    assert [before == after for before, after in zip(seen, seen[1:])] == [False] * len(SPINS)
    assert {values.split()[-1] for values in seen} == {"400", "600"}  # 섬세가 돌리는 데까지만 오간다


def test_spin_set_in_delicate_is_the_spin_seen_after_going_back_to_standard(home):
    machine = on(home, course="delicate")  # 맞춰 둔 값은 1200, 조작판에는 섬세가 돌리는 600
    machine.press("spin")
    assert panel(machine)["values"] == "40℃  헹굼 2번  탈수 400"
    machine.choose("normal")
    assert panel(machine)["values"] == "40℃  헹굼 2번  탈수 400"


@pytest.mark.parametrize("course, title, name", [("rinse-spin", "헹굼+탈수", "temp"), ("spin-only", "탈수", "temp"), ("spin-only", "탈수", "rinse")])
def test_button_the_course_does_not_use_explains_or_changes_nothing(home, course, title, name):
    why = {"temp": "세탁을 하지 않아 온도를", "rinse": "헹굼을 하지 않아 헹굼 횟수를"}[name]
    machine = finished(home, course=course)  # 숨은 값도, 끝난 일의 표시도 그대로여야 한다
    assert ignored(machine, name) == f"'{title}' 코스는 {why} 맞출 수 없어요. 맞추려면 다른 코스를 골라 주세요."


def test_own_feature_explains_a_value_it_does_not_use(home):
    machine = own(home)  # 헹구고 탈수만 하는 기능이다
    assert panel(machine)["values"] == "내 말로 만든 기능"
    assert ignored(machine, "temp") == "'내 탈수'는 지금은 세탁을 하지 않아 온도를 맞출 수 없어요."


def test_value_set_on_the_body_wins_over_my_feature_for_one_run(home):
    machine = own(home)
    assert machine.press("spin") == "이번 한 번은 탈수를 400으로 돌려요. 기능이 정한 값보다 본체에서 맞춘 값이 먼저예요."
    assert machine.press("rinse") == "이번 한 번은 헹굼을 1번 해요. 기능이 정한 값보다 본체에서 맞춘 값이 먼저예요."
    assert (machine.hand, panel(machine)["values"]) == ({"spin": 400, "rinse": 1}, "손으로 맞춤  헹굼 1번  탈수 400")
    assert (machine.temp, machine.rinse, machine.spin) == (40, 2, 1200)  # 기본 코스의 값은 건드리지 않는다
    machine.press("start")
    assert work(machine) == [(0, 12, "헹굼 1번"), (12, 17, "탈수 400")]
    machine.press("done")
    assert (machine.hand, panel(machine)["values"]) == ({}, "내 말로 만든 기능")  # 한 번 돌리면 지워진다
    machine.press("start")
    assert work(machine) == [(0, 24, "헹굼 2번"), (24, 29, "탈수 800")]


def test_value_button_on_my_feature_goes_round_and_back_to_the_feature(home):
    machine = own(home)
    seen = []
    for _ in range(len(SPINS) + 1):
        said = machine.press("spin")
        seen.append(machine.hand.get("spin"))
    assert seen == [*SPINS, None] and said == "탈수 세기는 다시 만들 때 정한 값으로 돌려요."
    assert panel(machine)["values"] == "내 말로 만든 기능"


@pytest.mark.parametrize("change", [lambda machine: machine.press("dial"), lambda machine: machine.press("power")])
def test_value_set_on_the_body_is_dropped_when_the_course_or_power_changes(home, change):
    machine = own(home)
    machine.press("spin")
    change(machine)
    assert machine.hand == {}


def test_limit_still_holds_for_a_value_set_on_the_body(home):
    machine = own(home)
    machine.hand = {"spin": 5000}  # 버튼으로는 맞출 수 없는 값이 어떻게든 들어와도 가상 세탁기가 막는다
    machine.press("start")
    assert facts(machine, "state", "steps") == ("ERROR", [{"start": 0, "end": 24, "state": "RINSING", "detail": "헹굼 2번", "action": "rinse", "value": None}])


@pytest.mark.parametrize("name", ["dial", "mine", "temp", "rinse", "spin"])
def test_settings_cannot_change_while_running(home, name):
    assert ignored(started(home), name, 10) == BUSY


@pytest.mark.parametrize("title, name", [("내 탈수", "'내 탈수'는"), ("밤 헹굼", "'밤 헹굼'은"), ("울 코스 2", "'울 코스 2'는"), ("Night", "'Night'은(는)")])
def test_explanation_uses_the_particle_that_fits_the_title(home, title, name):
    put(home, "own", title)
    machine = on(home)
    machine.press("mine")
    assert ignored(machine, "temp") == f"{name} 지금은 세탁을 하지 않아 온도를 맞출 수 없어요."


@pytest.mark.parametrize("name", ["dial", "mine", "temp", "rinse", "spin"])
def test_settings_cannot_change_while_paused(home, name):
    assert ignored(paused(home), name) == HELD


@pytest.mark.parametrize(
    "ask, what", [(lambda machine: machine.press("temp"), "바꿀"), (lambda machine: machine.press("dial"), "바꿀"), (Machine.undo, "되돌릴")]
)
def test_refusal_while_paused_does_not_tell_to_press_pause(home, ask, what):
    said = ask(paused(home))
    assert said == HELD.replace("바꿀", what)
    assert "멈춤을 눌러" not in said  # 멈춰 둔 동안 그 버튼을 누르면 다시 돈다


@pytest.mark.parametrize(
    "ready, way_out",
    [
        (started, ["done"]),  # 끝날 때까지 기다리기
        (started, ["power", "power"]),  # 그만두려고 전원을 끄고, 다시 켜기
        (paused, ["start", "done"]),  # 시작을 눌러 끝까지 돌리기
        (paused, ["power", "power"]),
    ],
)
def test_what_the_refusal_tells_to_do_really_lets_the_setting_change(home, ready, way_out):
    machine = ready(home)
    said = machine.press("temp")
    assert said == (BUSY if ready is started else HELD) and "멈춤" not in said  # 멈춰도 바꿀 수 없으니 멈추라고 하지 않는다
    for name in way_out:
        machine.press(name)
    assert (machine.press("temp"), machine.temp) == ("", 60)


@pytest.mark.parametrize("name", ["dial", "temp", "rinse", "spin"])
def test_changing_a_setting_forgets_the_finished_run(home, name):
    machine = finished(home)
    assert machine.press(name) == ""
    assert shown(machine) is None


# 기본 코스


@pytest.mark.parametrize(
    "course, steps",
    [
        ("normal", STANDARD),
        ("delicate", [(0, 30, "세탁 40도"), (30, 54, "헹굼 2번"), (54, 62, "탈수 600")]),
        ("rinse-spin", [(0, 24, "헹굼 2번"), (24, 32, "탈수 1200")]),
        ("spin-only", [(0, 8, "탈수 1200")]),
    ],
)
def test_built_in_course_does_what_its_name_says(home, course, steps):
    machine = started(home, course=course)
    assert work(machine) == steps
    assert facts(machine, "state", "notes") == ("END", [[steps[-1][1], f"알림: {machine.run.title} 코스가 끝났어요"]])


def test_values_set_with_buttons_are_shown_and_used(home):
    machine = on(home)
    for name in ("temp", "rinse", "spin"):
        machine.press(name)
    assert panel(machine)["values"] == "60℃  헹굼 3번  탈수 1400"
    machine.press("start")
    assert work(machine) == [(0, 60, "세탁 60도"), (60, 96, "헹굼 3번"), (96, 104, "탈수 1400")]


@pytest.mark.parametrize("spin, done", [(400, 400), (600, 600), (800, 600), (1400, 600)])
def test_delicate_never_spins_faster_than_600(home, spin, done):
    machine = started(home, course="delicate", spin=spin)
    assert work(machine)[-1] == (54, 62, f"탈수 {done}")
    assert panel(machine)["values"].endswith(f"탈수 {done}")


@pytest.mark.parametrize("course", [course.id for course in BUILT_IN])
@pytest.mark.parametrize("temp, rinse, spin", [(TEMPS[0], RINSES[0], SPINS[0]), (TEMPS[-1], RINSES[-1], SPINS[-1])])
def test_every_value_on_the_panel_is_inside_the_safety_limits(home, course, temp, rinse, spin):
    assert shown(started(home, course=course, temp=temp, rinse=rinse, spin=spin))["state"] == "END"


# 시작과 화면에 보내는 것


def test_snapshot_before_any_run(home):
    assert Machine(home).snapshot() == {
        "hour": 22, "load_kg": 4, "door_open": False, "update": None,
        "panel": {"power": False, "course": "normal", "courses": COURSES, "values": "40℃  헹굼 2번  탈수 1200"},
        "run": None,
    }  # fmt: skip


def test_snapshot_of_a_run(home):
    assert shown(started(home, course="spin-only", hour=9)) == {
        "id": 1, "version": 1, "from": 0, "playing": True, "hour": 9, "total": 8, "state": "END",
        "steps": [{"start": 0, "end": 8, "state": "SPINNING", "detail": "탈수 1200", "action": "spin", "value": 1200}],
        "notes": [[8, "알림: 탈수 코스가 끝났어요"]],
    }  # fmt: skip


def test_snapshot_is_plain_json(home):
    screen = paused(home, load_kg=2.5).snapshot()
    assert json.loads(json.dumps(screen)) == screen


def test_done_stops_playing_at_the_end(home):
    machine = started(home)
    assert machine.busy()
    machine.press("done")
    assert facts(machine, "playing", "from", "total") == (False, 92, 92)
    assert not machine.busy()


def test_next_start_is_a_new_run_from_the_beginning(home):
    machine = finished(home)
    machine.press("start", 50)  # 돌고 있지 않을 때 온 minute는 쓰지 않는다
    assert facts(machine, "id", "version", "from", "playing") == (2, 1, 0, True)


def test_start_with_open_door_is_refused_and_uses_no_run_number(home):
    machine = on(home, door_open=True)
    assert ignored(machine, "start") == DOOR_OPEN
    machine.press("door")
    machine.press("start")
    assert facts(machine, "id", "playing") == (1, True)


# 멈춤과 이어 하기


@pytest.mark.parametrize("minute", MINUTES)
def test_pause_stops_at_that_minute_with_the_same_work_so_far(home, minute):
    machine = paused(home, minute)
    assert facts(machine, "state", "total", "from", "playing") == ("PAUSE", minute, minute, False)
    assert work(machine) == [(start, min(end, minute), detail) for start, end, detail in STANDARD if start < minute]
    assert machine.busy()


@pytest.mark.parametrize("minute", MINUTES)
def test_resume_continues_from_that_minute_and_does_the_same_work(home, minute):
    whole = shown(started(home))
    machine = paused(home, minute)
    machine.press("start")
    assert shown(machine) == {**whole, "version": 3, "from": minute}


def test_pause_without_a_minute_is_a_pause_at_the_start(home):
    assert paused(home, None).snapshot() == paused(home, 0).snapshot()


def test_resume_starts_where_the_washer_stopped_whatever_minute_comes(home):
    machine = paused(home, 30)
    machine.press("start", 80)
    assert facts(machine, "from", "state", "playing") == (30, "END", True)


def test_every_replay_raises_the_version_and_keeps_the_id(home):
    machine = started(home)
    seen = [facts(machine, "id", "version")]
    for minute in (10, None, 60, None):  # 멈춤, 이어 하기, 멈춤, 이어 하기
        machine.press("start", minute)
        seen.append(facts(machine, "id", "version"))
    assert seen == [(1, 1), (1, 2), (1, 3), (1, 4), (1, 5)]
    assert work(machine) == STANDARD


def test_pause_at_the_very_end_holds_back_the_last_notice_until_resumed(home):
    machine = paused(home, 92)
    assert (work(machine), shown(machine)["notes"]) == (STANDARD, [[92, "본체 정지 버튼으로 멈춤"]])
    machine.press("start")
    assert facts(machine, "state", "notes") == ("END", [[92, "알림: 표준 코스가 끝났어요"]])


def test_done_does_not_finish_a_paused_run(home):
    machine = paused(home)
    assert ignored(machine, "done") == ""
    assert machine.busy()


def test_door_opens_once_paused_and_blocks_resume_until_closed(home):
    machine = paused(home)
    assert (machine.press("door"), machine.door_open) == ("", True)
    assert ignored(machine, "start") == DOOR_OPEN
    machine.press("door")
    machine.press("start")
    assert facts(machine, "state", "from", "playing") == ("END", 30, True)
    assert work(machine) == STANDARD


def test_pause_inside_the_wait_of_an_own_feature(home):
    machine = running(home, PATIENT)
    machine.press("start", 25)
    assert work(machine) == [(0, 12, "헹굼 1번"), (12, 25, "기다림")]
    machine.press("start")
    assert (work(machine), facts(machine, "from", "state")) == (WAITING, (25, "END"))


# 화면이 보낸 시각이 이상할 때


@pytest.mark.parametrize("name", ["start", "door"])
def test_minute_below_zero_is_answered_not_raised(home, name):
    assert isinstance(started(home).press(name, -1), str)


@pytest.mark.parametrize("name", ["start", "door"])
@pytest.mark.parametrize("odd, meant", [(-1, 0), (None, 0), ("십 분", 0), ([], 0), (30.9, 30), (93, 92), (10**30, 92)])
def test_odd_minute_is_read_as_the_nearest_minute_the_screen_could_show(home, name, odd, meant):
    machine, plain = started(home), started(home)
    assert machine.press(name, odd) == plain.press(name, meant)
    assert machine.snapshot() == plain.snapshot()


def test_pause_past_the_end_is_a_pause_at_the_end(home):
    machine = paused(home, 9999)
    assert facts(machine, "state", "total", "from", "playing") == ("PAUSE", 92, 92, False)
    machine.press("start")
    assert facts(machine, "state", "from", "notes") == ("END", 92, [[92, "알림: 표준 코스가 끝났어요"]])


@pytest.mark.parametrize("odd", [None, -1, 0, 19])
@pytest.mark.parametrize("name, event, state", [("door", "door_close", "END"), ("start", "stop_button", "PAUSE")])
def test_minute_before_the_place_the_screen_plays_from_is_that_place(home, odd, name, event, state):
    machine = running(home, PATIENT)
    machine.press("door", 20)  # 화면은 20분부터 이어서 보여 주고 있다
    assert machine.press(name, odd) == ""
    assert machine.run.scene.events == ((20, "door_open"), (20, event))  # 지나간 시각으로 돌아가 일어나는 일은 없다
    assert facts(machine, "from", "state") == (20, state)


@pytest.mark.parametrize("minute", [None, 0, 25, 9999])
def test_door_press_while_paused_happens_at_the_minute_of_the_pause(home, minute):
    machine = running(home, PATIENT)
    machine.press("start", 25)
    assert (machine.press("door", minute), machine.door_open) == ("", True)
    assert machine.run.scene.events == ((25, "stop_button"), (25, "door_open"))
    assert facts(machine, "state", "total", "from", "playing") == ("PAUSE", 25, 25, False)


# 문


@pytest.mark.parametrize("ready", [Machine, on, finished])
def test_door_moves_by_hand_when_nothing_runs_even_while_off(home, ready):
    machine = ready(home)
    run = shown(machine)
    assert (machine.press("door", 5), machine.door_open) == ("", True)
    assert (machine.press("door"), machine.door_open) == ("", False)
    assert shown(machine) == run


@pytest.mark.parametrize("minute", [None, 0, 30, 60, 84, 91])
def test_door_is_locked_while_the_drum_turns(home, minute):
    assert ignored(started(home), "door", minute) == LOCKED


@pytest.mark.parametrize("minute, said", [(11, LOCKED), (12, ""), (41, ""), (42, LOCKED), (46, LOCKED), (47, "")])
def test_door_follows_the_state_at_that_minute(home, minute, said):
    machine = running(home, PATIENT)
    assert machine.press("door", minute) == said
    assert machine.door_open is (said == "")


def test_door_opened_in_a_wait_is_seen_by_the_feature(home):
    machine = running(home, NIGHT_SPIN)
    machine.press("door", 200)
    machine.press("door", 202)
    assert facts(machine, "version", "from", "playing", "state") == (3, 202, True, "END")
    assert shown(machine)["notes"] == [[200, "문이 열림"], [540, "알림: 문이 열려 아침 탈수는 하지 않았어요"]]
    assert [detail for *_, detail in work(machine)] == ["세탁 40도", "헹굼 2번", "탈수 400", "7시까지 기다림"]


def test_door_left_open_stops_the_next_spin(home):
    machine = running(home, PATIENT)
    machine.press("door", 20)
    assert facts(machine, "state", "total", "from", "playing") == ("ERROR", 42, 20, True)
    assert shown(machine)["notes"] == [[20, "문이 열림"], [42, "문이 열려 있어 돌리지 않음"]]


def test_door_closed_in_time_lets_the_spin_go_on(home):
    machine = running(home, PATIENT)
    machine.press("door", 20)
    machine.press("door", 30)
    assert (work(machine), facts(machine, "state", "from")) == (WAITING, ("END", 30))


def test_pause_keeps_the_door_events_before_it(home):
    machine = running(home, PATIENT)
    for name, minute in (("door", 20), ("door", 22), ("start", 30), ("start", None)):
        machine.press(name, minute)
    assert machine.run.scene.events == ((20, "door_open"), (22, "door_close"))
    assert (work(machine), facts(machine, "state", "from")) == (WAITING, ("END", 30))


def test_door_opened_and_closed_in_the_same_minute_is_closed_for_the_washer(home):
    machine = running(home, PATIENT)
    machine.press("door", 20)
    machine.press("door", 20)
    assert machine.run.scene.events == ((20, "door_open"), (20, "door_close"))
    assert (machine.door_open, shown(machine)["state"], work(machine)) == (False, "END", WAITING)


def test_door_opened_and_closed_in_the_same_minute_was_still_opened_for_the_feature(home):
    machine = running(home, NIGHT_SPIN)
    machine.press("door", 200)
    machine.press("door", 200)
    assert shown(machine)["notes"] == [[200, "문이 열림"], [540, "알림: 문이 열려 아침 탈수는 하지 않았어요"]]


def test_door_closed_while_paused_is_closed_for_the_washer(home):
    machine = running(home, PATIENT)
    for name, minute in (("door", 20), ("start", 25), ("door", None), ("start", None)):  # 기다릴 때 열고, 멈추고, 닫고, 이어 하기
        assert machine.press(name, minute) == ""
    assert machine.run.scene.events == ((20, "door_open"), (25, "door_close"))
    assert (machine.door_open, shown(machine)["state"], work(machine)) == (False, "END", WAITING)


def test_feature_knows_the_door_was_opened_while_paused(home):
    machine = running(home, NIGHT_SPIN)
    for name, minute in (("start", 86), ("door", None), ("door", None), ("start", None)):  # 약한 탈수 도중 멈추고, 열고, 닫고, 이어 하기
        assert machine.press(name, minute) == ""
    assert machine.run.scene.events == ((86, "door_open"), (86, "door_close"))
    assert [detail for *_, detail in work(machine) if detail.startswith("탈수")] == ["탈수 400"]
    assert work(machine)[2:] == [(84, 89, "탈수 400"), (89, 540, "7시까지 기다림")]  # 멈췄던 탈수는 끊기지 않고 마저 돈다
    assert shown(machine)["notes"] == [[86, "문이 열림"], [540, "알림: 문이 열려 아침 탈수는 하지 않았어요"]]


def test_door_moved_while_paused_leaves_the_paused_run_as_it_was(home):
    machine = paused(home)
    before = shown(machine)
    for is_open in (True, False, True):
        machine.press("door")
        assert (machine.door_open, machine.busy()) == (is_open, True)
        assert {**shown(machine), "version": 0} == {**before, "version": 0}
    assert machine.run.scene.events == ((30, "stop_button"), (30, "door_open"), (30, "door_close"), (30, "door_open"))


def test_door_moved_many_times_while_paused_ends_closed_and_the_run_goes_on(home):
    machine = running(home, PATIENT)
    for name, minute in (("door", 20), ("start", 25), *[("door", None)] * 5, ("start", None)):
        assert machine.press(name, minute) == ""
    assert (machine.door_open, shown(machine)["state"], work(machine)) == (False, "END", WAITING)


def test_pause_right_after_resuming_keeps_what_happened_in_the_first_pause(home):
    machine = running(home, NIGHT_SPIN)
    for name, minute in (("start", 86), ("door", None), ("door", None), ("start", None), ("start", 86)):
        assert machine.press(name, minute) == ""
    assert machine.run.scene.events == ((86, "door_open"), (86, "door_close"), (86, "stop_button"))
    assert facts(machine, "state", "total", "notes") == ("PAUSE", 86, [[86, "문이 열림"], [86, "본체 정지 버튼으로 멈춤"]])
    machine.press("start")
    assert shown(machine)["notes"] == [[86, "문이 열림"], [540, "알림: 문이 열려 아침 탈수는 하지 않았어요"]]


def test_door_stays_locked_mid_spin_after_a_pause_and_resume(home):
    machine = running(home, NIGHT_SPIN)
    for name, minute in (("start", 86), ("door", None), ("door", None), ("start", None)):
        machine.press(name, minute)
    assert ignored(machine, "door", 87) == LOCKED  # 멈춘 동안에만 열 수 있었다


def test_next_run_starts_clean_after_a_run_with_the_door_open(home):
    machine = running(home, PATIENT)
    machine.press("door", 20)
    machine.press("done")
    assert ignored(machine, "start") == DOOR_OPEN
    machine.press("door")
    machine.press("start")
    assert facts(machine, "id", "version", "state", "notes") == (2, 1, "END", [[47, "알림: 끝"]])


# 내 기능


def test_own_feature_runs_as_it_was_made(home):
    machine = running(home, SHORT)
    assert (machine.run.title, work(machine)) == ("내 탈수", [(0, 24, "헹굼 2번"), (24, 29, "탈수 800")])
    assert facts(machine, "state", "notes") == ("END", [[29, "알림: 끝"]])


@pytest.mark.parametrize("hour, total", [(22, 548), (14, 92)])
def test_own_feature_sees_the_hour_of_this_washer(home, hour, total):
    assert facts(running(home, NIGHT_SPIN, hour=hour), "hour", "total") == (hour, total)


def test_own_feature_cannot_pass_the_safety_limits_in_this_house(home):
    put(home, "heavy", "무게만큼 탈수", HEAVY, load_kg=3)
    machine = on(home, load_kg=4)
    machine.press("mine")
    assert machine.press("start") == ""
    assert facts(machine, "state", "total", "steps", "notes") == ("ERROR", 0, [], [[0, "회전수 1600: 200~1400만 됨"]])
    machine.press("done")
    assert not machine.busy()


@pytest.mark.parametrize(
    "tamper, said",
    [
        (lambda folder: (folder / "feature.py").write_text(SHORT.replace("800", "1400"), encoding="utf-8"), CHANGED),
        (lambda folder: (folder / "feature.json").write_text("{}", encoding="utf-8"), CHANGED),
        (lambda folder: (folder / "scenes.json").unlink(), "기능 파일이 없어 돌리지 않았습니다."),
    ],
)
def test_tampered_feature_does_not_start(home, tamper, said):
    machine = own(home)
    tamper(files_of(home))
    assert ignored(machine, "start") == said
    assert not machine.busy()


def test_tampering_while_paused_cannot_change_the_run(home):
    machine = running(home, SHORT)
    machine.press("start", 10)
    (files_of(home) / "feature.py").write_text(SHORT.replace("800", "1400"), encoding="utf-8")
    machine.press("start")
    assert work(machine) == [(0, 24, "헹굼 2번"), (24, 29, "탈수 800")]
    machine.press("done")
    assert ignored(machine, "start") == CHANGED


def test_feature_the_checker_no_longer_accepts_is_refused_with_a_word(home, monkeypatch):
    machine = own(home)
    monkeypatch.setattr(checker, "MAX_CHARS", 10)
    assert ignored(machine, "start") == UNSAFE_NOW
    assert not machine.busy()


def test_start_passes_on_whatever_reason_the_feature_was_not_opened_for(home, monkeypatch):
    def refuse(home, name, **options):
        raise Refused("기능 파일을 읽을 수 없어 돌리지 않았습니다.")

    machine = own(home)
    monkeypatch.setattr("screen.machine.open_feature", refuse)  # 꺼내는 쪽이 어떤 말로 거절하든 그 말 그대로다
    assert ignored(machine, "start") == "기능 파일을 읽을 수 없어 돌리지 않았습니다."
    assert not machine.busy()


# 업데이트와 되돌리기


def test_updated_turns_on_chooses_the_new_course_and_shows_the_update(home):
    put(home, "short-spin", "짧은 탈수")
    machine = Machine(home)
    machine.updated("짧은 탈수", "my:short-spin")
    assert (machine.power, panel(machine)["course"]) == (True, "my:short-spin")
    assert machine.snapshot()["update"] == {"id": 1, "title": "업데이트 중", "after": "새 기능이 들어왔어요", "course": "짧은 탈수"}
    assert (machine.press("updated"), machine.snapshot()["update"]) == ("", None)


@pytest.mark.parametrize("course", [None, "my:nothing", "표준"])
def test_updated_with_a_course_that_is_not_there_chooses_standard(home, course):
    machine = on(home, course="spin-only")
    machine.updated("없는 기능", course)
    assert panel(machine)["course"] == "normal"


def test_updated_does_not_die_when_the_record_cannot_be_read_just_after_the_change(home):
    put(home, "own", "내 탈수")  # 넣기는 끝났는데 그 바로 뒤에 기록을 읽지 못한다
    record = home / "setup.json"
    kept = record.read_bytes()
    record.write_text("[{", encoding="utf-8")
    machine = Machine(home)
    machine.updated("내 탈수", "my:own")
    assert (machine.power, machine.update) == (True, {"id": 1, "title": "업데이트 중", "after": "새 기능이 들어왔어요", "course": "내 탈수"})
    assert ignored(machine, "start") == UNREADABLE  # 방금 넣은 기능 대신 표준을 돌리지 않는다
    record.write_bytes(kept)
    assert (panel(machine)["course"], machine.press("start"), machine.run.title) == ("my:own", "", "내 탈수")


@pytest.mark.parametrize("asked, chosen", [("my:own", "my:own"), ("my:other", "my:other"), ("delicate", "delicate"), (None, "normal"), ("표준", "normal")])
def test_updated_without_a_readable_record_chooses_what_was_asked_unless_it_cannot_be_a_course(home, asked, chosen):
    machine = unreadable(home)
    machine.choose("spin-only")
    machine.updated("어떤 기능", asked)  # 내 기능은 있는지 알 수 없으니 말한 대로 골라 둔다. 기록이 돌아오면 그때 가려진다
    assert machine.course == chosen


def test_update_without_a_readable_record_still_gets_a_number_the_screen_has_not_seen(home):
    put(home, "own", "내 탈수")
    machine = Machine(home)
    machine.updated("내 탈수", "my:own")  # 이 업데이트가 아직 표시창에 떠 있다
    (home / "setup.json").write_text("[{", encoding="utf-8")
    for number in (2, 3):  # 화면은 번호가 달라져야 새 업데이트로 안다
        machine.updated("내 탈수", None, back=True)
        assert machine.update == {"id": number, "title": "전으로 되돌리는 중", "after": "되돌렸어요", "course": "내 탈수"}
    assert machine.course == "normal"


def test_undo_answers_even_when_the_record_cannot_be_read_right_after_it(home, monkeypatch):
    def rollback_then_break(home, seen, **options):
        after = rollback(home, seen, **options)
        (home / "setup.json").write_text("[{", encoding="utf-8")
        return after

    put(home, "one", "가 기능")
    put(home, "two", "나 기능")
    monkeypatch.setattr("screen.machine.rollback", rollback_then_break)
    machine = Machine(home, course="my:two")
    assert machine.undo() == "되돌렸어요. 지금 들어 있는 내 기능: '가 기능'."  # 되돌린 것은 사실이다
    assert (machine.course, machine.update["title"], machine.update["course"]) == ("normal", "전으로 되돌리는 중", "나 기능")


def test_undo_removes_the_last_feature_and_falls_back_to_standard(home):
    put(home, "one", "가 기능")
    put(home, "two", "나 기능")
    machine = Machine(home, course="my:two")
    assert machine.undo() == "되돌렸어요. 지금 들어 있는 내 기능: '가 기능'."
    assert (machine.power, panel(machine)["course"]) == (True, "normal")
    assert panel(machine)["courses"] == [*COURSES, {"id": "my:one", "title": "가 기능", "mine": True}]
    assert machine.update == {"id": 3, "title": "전으로 되돌리는 중", "after": "되돌렸어요", "course": "나 기능"}


def test_undo_of_the_only_feature_leaves_none(home):
    machine = own(home)
    assert machine.undo() == NONE_LEFT
    assert panel(machine)["courses"] == COURSES


def test_undo_names_every_feature_that_is_left_and_ends_with_a_full_stop(home):
    for name, title in (("one", "가 기능"), ("two", "살살 빨아 주세요."), ("three", "다 기능")):
        put(home, name, title)
    machine = Machine(home)
    assert machine.undo() == "되돌렸어요. 지금 들어 있는 내 기능: '가 기능', '살살 빨아 주세요.'."  # 따옴표가 있어 제목의 마침표와 겹치지 않는다
    assert machine.undo() == "되돌렸어요. 지금 들어 있는 내 기능: '가 기능'."
    assert machine.undo() == NONE_LEFT


@pytest.mark.parametrize("seen", [None, 2])
def test_undo_from_the_screen_that_shows_the_washer_as_it_is_goes_through(home, seen):
    put(home, "one", "가 기능")
    put(home, "two", "나 기능")
    machine = Machine(home)
    assert machine.undo(seen) == "되돌렸어요. 지금 들어 있는 내 기능: '가 기능'."
    assert (read_setup(home).number, machine.update["course"]) == (3, "나 기능")


@pytest.mark.parametrize("seen", [1, 0, 3, -1])  # 가 기능만 넣은 때, 빈 세탁기일 때, 아직 오지 않은 번호
def test_undo_from_a_screen_that_is_out_of_date_undoes_nothing(home, seen):
    put(home, "one", "가 기능")
    put(home, "two", "나 기능")  # 고객의 화면이 모르는 사이 다른 화면에서 넣었다
    machine = on(home, course="my:two")
    before = state(machine)
    assert machine.undo(seen) == STALE
    assert state(machine) == before and machine.update is None  # 표시창에 되돌리는 장면도 뜨지 않는다
    assert [feature.title for feature in read_setup(home).features] == ["가 기능", "나 기능"]
    assert read_setup(home).number == 2


def test_stale_undo_is_refused_for_what_is_running_before_anything_else(home):
    put(home, "one", "가 기능")
    machine = started(home)
    assert machine.undo(0) == BUSY.replace("바꿀", "되돌릴")
    assert read_setup(home).number == 1


def test_undo_with_nothing_to_undo_changes_nothing(home):
    machine = Machine(home)
    before = state(machine)
    assert machine.undo() == "되돌릴 것이 없습니다."
    assert state(machine) == before and not home.exists()


@pytest.mark.parametrize("ready", [started, paused])
def test_undo_is_refused_while_busy(home, ready):
    put(home, "short-spin", "짧은 탈수")
    machine = ready(home)
    before = state(machine)
    assert machine.undo().startswith("도는 중에는 되돌릴 수 없어요." if ready is started else "멈춰 둔 일이 있어 되돌릴 수 없어요.")
    assert state(machine) == before and read_setup(home).number == 1


def test_second_undo_names_the_feature_it_removed(home):
    put(home, "one", "가 기능")
    put(home, "two", "나 기능")
    machine = Machine(home)
    machine.undo()
    assert machine.update["course"] == "나 기능"
    machine.undo()
    assert (read_setup(home).features, machine.update["course"]) == ((), "가 기능")


def test_undo_shows_the_whole_title_even_with_a_colon_in_it(home):
    put(home, "night", "밤: 조용히")
    machine = Machine(home)
    machine.undo()
    assert machine.update["course"] == "밤: 조용히"


def test_undo_after_done_forgets_the_finished_run(home):
    put(home, "short-spin", "짧은 탈수")
    machine = finished(home)
    machine.undo()
    assert (shown(machine), read_setup(home).features) == (None, ())


def test_undo_of_an_improvement_runs_the_older_version_again(home):
    put(home, "own", "내 탈수")
    machine = own(home, SHORT.replace("800", "1000"))
    assert machine.undo() == "되돌렸어요. 지금 들어 있는 내 기능: '내 탈수'."
    assert machine.update["course"] == "내 탈수"
    machine.press("mine")
    machine.press("start")
    assert work(machine)[-1] == (24, 29, "탈수 800")
