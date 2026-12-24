"""말로 본체 움직이기 시험. 버튼과 같은 말은 그대로 하고, 새 기능을 바라는 말에는 본체가 조금도 달라지면 안 된다."""

import time
from pathlib import Path

import pytest

from core.package import save
from core.setup import install, read_setup
from screen.commands import obey, stops
from screen.machine import Machine
from screen.words import josa

STARTED = "'표준'을 시작했어요."
WENT_ON = "'표준'을 이어서 돌려요."
STOPPED = "멈췄어요. 이어서 하려면 '계속해 줘'라고 말해 주세요."
BUSY = "도는 중에는 바꿀 수 없어요. 끝날 때까지 기다리거나, 그만두려면 전원을 꺼 주세요."
HELD = "멈춰 둔 일이 있어 바꿀 수 없어요. 시작을 눌러 끝까지 돌리거나, 그만두려면 전원을 꺼 주세요."
LOCKED = "도는 중이라 문이 잠겨 있어요. 멈춤을 누르면 열 수 있어요."
DOOR_OPEN = "문이 열려 있어요. 문을 닫고 시작을 눌러 주세요."
NOTHING_TO_UNDO = "되돌릴 것이 없습니다."
STALE = "그 사이 세탁기의 기능이 바뀌었습니다. 지금 모습을 보고 다시 정해 주세요."
MISSED = "뒤에 한 말은 알아듣지 못했어요. 다시 말해 주세요."
CHANGED = "설치한 뒤에 기능 파일이 바뀌어 돌리지 않았습니다."

SOFT = "def feature(washer):\n    washer.spin(400, 5)\n"
MINE = "my:soft-spin"  # put()으로 넣은 내 기능의 코스
STANDARD = ["세탁 40도", "헹굼 2번", "탈수 1200"]  # 표준 코스가 하는 일

WISHES = [
    "밤에는 살살 탈수해 줘", "헹굼 두 번 하고 800으로 5분 탈수해 줘", "탈수해 줘", "세탁해 줘", "120도로 삶아 줘",
    "끝나면 문 열어 줘", "밤 10시 넘으면 멈춰 줘", "40도로 30분 빨고 헹굼 세 번 해 줘", "탈수 800으로 5분만 해 줘",
    "아침 7시에 시작해 줘", "표준 코스 끝나면 알려 줘", "문 열리면 멈춰 줘", "빨래 끝나면 전원 꺼 줘", "30분 뒤에 시작해 줘",
    "10분만 돌려 줘", "조용히 시작해 줘", "헹굼 한 번 더 해 줘", "40도로 빨아 줘", "탈수 800으로 돌려 줘", "표준보다 세게 돌려 줘",
    "탈수만 해 줘", "탈수 약하게", "시작하면 알려 줘", "켜자마자 시작해 줘", "문 닫으면 시작해 줘", "소리 꺼 줘", "알림 켜 줘",
    "매일 7시에 표준 돌려 줘", "표준 두 번 돌려 줘", "40도 말고 60도",
]  # fmt: skip


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "washer"


def put(home: Path, title: str, name: str = "soft-spin") -> None:
    """고객이 승낙한 것처럼 내 기능 하나를 세탁기에 넣는다."""
    scenes = [{"title": "끝까지 돈다", "expect": {"state": "END"}}]
    install(home, save(home.parent / "made", name, title, SOFT, scenes, "살살 탈수해 줘"), read_setup(home).number)


def spoil(home: Path) -> None:
    """설치한 뒤에 누가 기능 파일을 고쳐 쓴 것처럼 만든다."""
    for path in (home / "features").rglob("feature.py"):
        path.write_text(SOFT.replace("400, 5", "1400, 15"), encoding="utf-8")


def running(home: Path, **settings) -> Machine:
    machine = Machine(home, **settings)
    assert obey("시작해", machine) == STARTED
    return machine


def paused(home: Path) -> Machine:
    machine = running(home)
    assert obey("멈춰", machine, 30) == STOPPED
    return machine


def look(machine: Machine) -> dict:
    """본체와 세탁기 폴더에 남은 것 전부. 못 알아들은 말이나 거절한 말 뒤에는 이것이 그대로여야 한다."""
    return {**vars(machine), "screen": machine.snapshot(), "setup": read_setup(machine.home)}


def ignored(text: str, machine: Machine, minute: int | None = None, seen: int | None = None) -> str | None:
    """말을 듣고도 아무것도 바뀌지 않았는지 보고, 고객에게 한 말을 돌려준다."""
    before = look(machine)
    said = obey(text, machine, minute, seen)
    assert look(machine) == before
    return said


def undone(*left: str) -> str:
    """되돌렸을 때 본체가 하는 말. left는 남은 내 기능의 이름. 문장은 screen/machine.py의 것이라, 거기서 바뀌면 여기 한 곳만 고치면 된다."""
    names = ", ".join(f"'{title}'" for title in left)
    return f"되돌렸어요. 지금 들어 있는 내 기능: {names}." if left else "되돌렸어요. 이제 들어 있는 내 기능이 없어요."


def work(machine: Machine) -> list[str]:
    return [step.detail for step in machine.run.washer.steps]


# 버튼과 같은 말


def test_start_runs_the_chosen_course(home):
    machine = Machine(home)
    assert obey("시작해", machine) == STARTED
    assert (machine.power, machine.run.playing, work(machine)) == (True, True, STANDARD)


@pytest.mark.parametrize("text", ["시작", "돌려 줘", "세탁 시작", "세탁기 돌려 줘", "빨래를 돌려 줘", "다시 시작해 줘", "계속해 줘", "이어서 돌려 줘"])
def test_every_way_of_saying_start(home, text):
    machine = Machine(home)
    assert obey(text, machine) == STARTED
    assert machine.run.playing


@pytest.mark.parametrize("text", ["멈춰", "멈춤", "정지", "일시정지", "스톱", "그만해", "중지해 줘", "잠깐만 멈춰 줘", "세탁기를 멈춰 줘"])
def test_every_way_of_saying_stop(home, text):
    machine = running(home)
    assert obey(text, machine, 30) == STOPPED
    assert (machine.run.washer.state, machine.run.washer.minute, machine.run.playing) == ("PAUSE", 30, False)


def test_start_after_a_stop_goes_on_from_there(home):
    machine = paused(home)
    first = machine.run.id
    assert obey("이어서 돌려 줘", machine, 30) == WENT_ON  # 새로 시작한 것이 아니다
    assert (machine.run.id, machine.run.playing, machine.run.begin) == (first, True, 30)
    assert (machine.run.washer.state, work(machine)) == ("END", STANDARD)


@pytest.mark.parametrize(
    "text",
    ["멈춰 멈춰", "멈춰!! 멈춰!!", "멈춰, 멈춰!", "야 멈춰", "제발 좀 멈춰", "멈춰라", "멈춰!", "그만", "잠깐만", "잠깐", "일시 정지", "일시 중지", "스탑", "세탁 멈춰", "빨래 멈춰 줘", "작동 중지"],
)
def test_stop_is_understood_however_it_is_said(home, text):
    machine = running(home)
    assert obey(text, machine, 30) == STOPPED  # 거듭 외쳐도 한 번 멈추고 한 번 대답한다
    assert machine.run.washer.state == "PAUSE"


def test_stop_reply_ends_with_a_full_stop_like_the_others(home):
    assert obey("멈춰", running(home), 30).endswith(".")


def test_words_the_stop_reply_tells_to_say_go_on_with_the_work(home):
    machine = running(home)
    words = obey("멈춰", machine, 30).split("'")[1]  # 답이 일러 준 말을 그대로 한다
    assert words == "계속해 줘"
    assert obey(words, machine, 30) == WENT_ON
    assert (machine.run.playing, machine.run.washer.state) == (True, "END")


@pytest.mark.parametrize(
    "text",
    [
        "빨리 멈춰", "멈춰 빨리", "멈춰 제발", "멈춰 봐", "좀 멈춰 봐", "아 멈춰", "어 멈춰", "잠시만", "정지시켜 줘", "중단해 줘", "그만둬",
        "멈추세요", "멈춰 주세요 제발", "빨리 좀 멈춰 주세요", "아, 멈춰!", "잠깐만요!", "잠시 멈춰 줘", "그만 돌려 줘", "세탁기 좀 멈춰 봐", "STOP",
        "멈춰! 멈춰! 제발!", "멈춰. 멈춰.", "그만! 그만!", "멈춰…", "잠깐만요…!",
    ],
)  # fmt: skip
def test_stop_said_in_a_hurry_is_understood(home, text):
    machine = running(home)
    assert obey(text, machine, 30) == STOPPED  # 도는 세탁기 앞에서 이 말을 놓치면 세탁기는 계속 돈다
    assert (machine.run.washer.state, machine.run.playing) == ("PAUSE", False)


@pytest.mark.parametrize("text", ["멈춰! 문 열어!", "멈춰. 문 열어 줘.", "멈춰!! 문 좀 열어 줘?", "멈춰… 문 열어 줘"])
def test_stop_and_an_order_said_as_two_sentences_are_done_in_that_order(home, text):
    machine = running(home)
    assert obey(text, machine, 30) == f"{STOPPED} 문을 열었어요."
    assert (machine.run.washer.state, machine.door_open) == ("PAUSE", True)


@pytest.mark.parametrize("text", ["멈춰! 물이 새!", "잠깐만! 양말을 안 넣었어.", "그만! 그만! 소리가 이상해", "멈춰. 문 열고 세제 더 넣을게"])
def test_stop_sentence_stops_a_running_washer_whatever_is_said_after_it(home, text):
    machine = running(home)
    assert obey(text, machine, 30) == f"{STOPPED} {MISSED}"  # 뒤의 말은 하지 않고, 못 알아들었다고 말한다
    assert (machine.run.washer.state, machine.door_open) == ("PAUSE", False)


@pytest.mark.parametrize("ready", [Machine, paused])
def test_stop_sentence_with_words_not_known_is_not_an_order_when_nothing_turns(home, ready):
    assert ignored("멈춰! 물이 새!", ready(home), 30) is None  # 멈출 것이 없으니 급할 것도 없다. 새 기능을 바라는 말로 넘긴다


@pytest.mark.parametrize(
    "text",
    [
        "빨리 돌려 줘", "그만 좀 시끄럽게 해 줘", "멈추지 말고 끝까지 돌려 줘", "밤에는 멈춰 줘", "잠깐만 기다려 줘", "잠깐만 세탁해 줘", "잠시 세탁해 줘",
        "그만큼만 돌려 줘", "멈춰야 할 때 알려 줘", "멈춰, 물이 새", "멈추고 5분 뒤에 다시 시작해 줘", "세탁 그만하고 탈수해 줘", "잠깐 세탁기 좀 봐 줘", "빨리 좀",
    ],
)  # fmt: skip
def test_wish_that_holds_a_stop_word_is_not_an_order_whether_the_washer_turns_or_not(home, text):
    assert ignored(text, running(home), 30) is None
    assert ignored(text, Machine(home)) is None
    assert not stops(text)


# 멈추라는 말인지만 묻기(화면이 도는 세탁기 앞에서 말을 가를 때 쓴다)


@pytest.mark.parametrize(
    "text",
    [
        "멈춰", "멈춰 줘", "그만", "잠깐만", "일시정지", "빨리 좀 멈춰 주세요", "멈춰 멈춰!", "  멈춰\n", "멈추고 문 열어 줘", "멈춰, 문 열어 줘", "멈춰! 문 열어!",
        "정지하고 전원 꺼 줘", "멈춰! 물이 새!", "잠깐만! 양말을 안 넣었어.",
    ],
)  # fmt: skip
def test_what_stops_calls_a_stop_does_stop_a_running_washer(home, text):
    assert stops(text)
    machine = running(home)
    assert obey(text, machine, 30).startswith(STOPPED)
    assert machine.run is None or not machine.run.playing


@pytest.mark.parametrize(
    "text",
    ["", "   ", "시작해 줘", "계속해 줘", "문 열어 줘", "문 열고 멈춰 줘", "60도로 맞추고 멈춰", "빨리 돌려 줘", "멈추지 마", "밤에는 멈춰 줘", "멈춰, 물이 새", "되돌려 줘"],
)
def test_what_does_not_begin_with_a_stop_is_not_called_a_stop(text):
    assert not stops(text)


@pytest.mark.parametrize("title, text", [("그만", "그만 돌려 줘"), ("잠깐만", "잠깐만 해 줘"), ("멈춰! 물이 새!", "멈춰! 물이 새!")])
def test_stop_wins_over_my_feature_of_that_name_while_the_washer_turns(home, title, text):
    put(home, title)
    assert stops(text)  # 내 기능의 이름을 모르는 채로 한 말이다. 그래도 어긋나지 않는다
    machine = running(home)
    assert obey(text, machine, 30).startswith(STOPPED)
    assert machine.run.washer.state == "PAUSE"


@pytest.mark.parametrize(
    "text, name, before, reply",
    [
        ("전원 켜 줘", "power", False, "전원을 켰어요."),
        ("세탁기 켜줘", "power", False, "전원을 켰어요."),
        ("전원 꺼 줘", "power", True, "전원을 껐어요."),
        ("세탁기를 꺼 줘", "power", True, "전원을 껐어요."),
        ("꺼", "power", True, "전원을 껐어요."),
        ("꺼라", "power", True, "전원을 껐어요."),
        ("당장 꺼 줘", "power", True, "전원을 껐어요."),
        ("문 열어 줘", "door_open", False, "문을 열었어요."),
        ("문을 닫아 주세요", "door_open", True, "문을 닫았어요."),
    ],
)
def test_power_and_door_words_press_that_button(home, text, name, before, reply):
    machine = Machine(home, **{name: before})
    assert obey(text, machine) == reply
    assert getattr(machine, name) is not before


@pytest.mark.parametrize(
    "text, settings, reply",
    [
        ("전원 꺼 줘", {}, "이미 꺼져 있어요."),
        ("전원 켜 줘", {"power": True}, "이미 켜져 있어요."),
        ("문 닫아 줘", {}, "문이 이미 닫혀 있어요."),
        ("문 열어 줘", {"door_open": True}, "문이 이미 열려 있어요."),
        ("멈춰", {}, "지금은 돌고 있지 않아요."),
    ],
)
def test_order_already_done_changes_nothing(home, text, settings, reply):
    assert ignored(text, Machine(home, **settings)) == reply


def test_start_while_running_changes_nothing(home):
    assert ignored("시작해", running(home), 30) == "이미 돌고 있어요."


def test_stop_while_stopped_changes_nothing(home):
    assert ignored("멈춰", paused(home), 30) == "지금은 돌고 있지 않아요."


def test_power_off_while_running_gives_up_the_work(home):
    machine = running(home)
    assert obey("전원 꺼 줘", machine, 30) == "전원을 꺼서 하던 일을 그만뒀어요."
    assert (machine.power, machine.run) == (False, None)


# 말투와 띄어쓰기


@pytest.mark.parametrize(
    "text",
    ["시작해 줘", "시작해줘요", "시작해 주세요.", "시작해 줄래요?", "시작해 주라", "시작해요", "시작해!!!", "시작해~~", "  시작해  ", "시작.\n", "시작해 줘…"],
)
def test_polite_endings_and_punctuation_are_ignored(home, text):
    assert obey(text, Machine(home)) == STARTED


@pytest.mark.parametrize(
    "text, reply",
    [
        ("문열어줘", "문을 열었어요."),
        ("문 좀 열어 줄래?", "문을 열었어요."),
        ("전원켜줘", "전원을 켰어요."),
        ("60 도", "온도를 60도로 맞췄어요."),
        ("헹굼3번", "헹굼을 3번으로 맞췄어요."),
        ("탈수800으로맞춰줘", "탈수를 800으로 맞췄어요."),
    ],
)
def test_spacing_does_not_matter(home, text, reply):
    assert obey(text, Machine(home)) == reply


@pytest.mark.parametrize(
    "text, reply",
    [
        ("시작해 주십시오", STARTED),
        ("시작해 주시겠어요?", STARTED),
        ("시작해 주실래요", STARTED),
        ("시작해라", STARTED),
        ("문 열어 주십시오", "문을 열었어요."),
        ("문 열어라", "문을 열었어요."),
    ],
)
def test_more_polite_endings_are_ignored_too(home, text, reply):
    assert obey(text, Machine(home)) == reply


@pytest.mark.parametrize(
    "text, reply",
    [
        ("지금 시작해 줘", STARTED),
        ("문을 좀 열어 줘", "문을 열었어요."),
        ("전원 좀 켜 줘", "전원을 켰어요."),
        ("온도 60으로 맞춰 줘", "온도를 60도로 맞췄어요."),
        ("60℃로 맞춰 줘", "온도를 60도로 맞췄어요."),
        ("헹굼 횟수를 3번으로 바꿔 줘", "헹굼을 3번으로 맞췄어요."),
        ("섬세 코스 선택해 줘", "'섬세'를 골랐어요."),
        ("방금 설치한 거 되돌려 줘", NOTHING_TO_UNDO),
    ],
)
def test_common_ways_of_saying_an_order_are_understood(home, text, reply):
    assert obey(text, Machine(home)) == reply


@pytest.mark.parametrize("text", ["빨리 돌려 줘", "지금 말고 나중에 시작해 줘", "좀 더 세게 돌려 줘", "좀 조용히 시작해 줘", "야간에는 시작해 줘", "지금"])
def test_word_in_front_that_changes_the_meaning_is_not_dropped(home, text):
    assert ignored(text, Machine(home)) is None


# 값 맞추기


@pytest.mark.parametrize(
    "text, name, value",
    [
        ("60도", "temp", 60),
        ("60도로 맞춰 줘", "temp", 60),
        ("온도 60도로 바꿔 줘", "temp", 60),
        ("물 온도를 60도로 설정해 줘", "temp", 60),
        ("헹굼 세 번으로 바꿔 줘", "rinse", 3),
        ("헹굼 3회", "rinse", 3),
        ("헹굼은 네 번으로 해 줘", "rinse", 4),
        ("탈수 800으로", "spin", 800),
        ("탈수를 800으로 맞춰 줘", "spin", 800),
        ("탈수 800rpm", "spin", 800),
        ("탈수 800 RPM으로 바꿔 줘", "spin", 800),
    ],
)
def test_value_is_set_as_said(home, text, name, value):
    machine = Machine(home)
    assert obey(text, machine) is not None
    assert getattr(machine, name) == value


@pytest.mark.parametrize("word, times", [("한", 1), ("두", 2), ("세", 3), ("네", 4), ("다섯", 5)])
def test_rinse_count_is_understood_as_a_word(home, word, times):
    machine = Machine(home)
    assert obey(f"헹굼 {word} 번", machine) == f"헹굼을 {times}번으로 맞췄어요."
    assert machine.rinse == times


@pytest.mark.parametrize(
    "text, name, value",
    [("20도", "temp", 20), ("95도", "temp", 95), ("헹굼 1번", "rinse", 1), ("헹굼 5번", "rinse", 5), ("탈수 200", "spin", 200), ("탈수 1400", "spin", 1400)],
)
def test_value_on_the_limit_is_set(home, text, name, value):
    machine = Machine(home)
    assert obey(text, machine) is not None
    assert getattr(machine, name) == value


@pytest.mark.parametrize(
    "text, limits",
    [
        ("19도", "20에서 95"),
        ("96도로 맞춰 줘", "20에서 95"),
        ("0도", "20에서 95"),
        ("120도로 맞춰 줘", "20에서 95"),
        ("헹굼 0번", "1에서 5"),
        ("헹굼 6번", "1에서 5"),
        ("헹굼 여섯 번", "1에서 5"),
        ("헹굼 열두 번으로 바꿔 줘", "1에서 5"),
        ("탈수 199", "200에서 1400"),
        ("탈수 1401", "200에서 1400"),
        ("탈수 2000으로 맞춰 줘", "200에서 1400"),
        ("탈수 99999999999999999999", "200에서 1400"),
    ],
)
def test_value_past_the_limit_is_refused_with_the_limits_named(home, text, limits):
    assert ignored(text, Machine(home)).startswith(f"{limits} 사이로만 맞출 수 있어요.")


def test_value_past_the_limit_leaves_my_feature_chosen(home):
    put(home, "밤 탈수")
    assert "20에서 95" in ignored("120도로 맞춰 줘", Machine(home, power=True, course=MINE))


def test_values_said_are_the_ones_used(home):
    machine = Machine(home)
    obey("60도로 맞추고 헹굼 세 번으로 바꾸고 탈수 800으로 맞추고 시작해 줘", machine)
    assert work(machine) == ["세탁 60도", "헹굼 3번", "탈수 800"]


@pytest.mark.parametrize("ready", [running, paused])
@pytest.mark.parametrize("text", ["60도로 맞춰 줘", "헹굼 세 번", "탈수 800으로", "섬세 코스로 바꿔 줘", "섬세 돌려 줘"])
def test_nothing_can_be_set_or_chosen_while_busy(home, ready, text):
    assert ignored(text, ready(home), 30)  # 까닭을 말하고 아무것도 바꾸지 않는다


@pytest.mark.parametrize("ready, reply", [(running, BUSY), (paused, HELD)])
def test_refusal_while_busy_is_the_one_the_buttons_give(home, ready, reply):
    machine = ready(home)
    assert ignored("60도로 맞춰 줘", machine, 30) == ignored("섬세 코스로 바꿔 줘", machine, 30) == machine.press("temp", 30) == reply


@pytest.mark.parametrize("text", ["60도로 맞춰 줘", "섬세 코스로 바꿔 줘"])
def test_refusal_while_stopped_does_not_tell_to_press_stop(home, text):
    assert "멈춤을 눌러" not in obey(text, paused(home), 30)  # 멈춰 둔 동안 그 버튼을 누르면 다시 돈다


@pytest.mark.parametrize("text", ["표준 돌려 줘", "표준 코스 시작해 줘"])
def test_asking_for_the_course_on_hold_goes_on_with_it(home, text):
    machine = paused(home)
    assert obey(text, machine, 30) == WENT_ON  # 바꾸는 일이 아니다. "바꿀 수 없어요. 시작을 눌러…"라고 답하지 않는다
    assert (machine.run.playing, machine.run.begin) == (True, 30)


def test_asking_for_the_course_that_is_running_changes_nothing(home):
    assert ignored("표준 돌려 줘", running(home), 30) == "이미 돌고 있어요."


def test_the_sentence_the_phone_offers_goes_on_with_my_feature_on_hold(home):
    put(home, "밤 탈수")
    machine = Machine(home)
    obey("밤 탈수 시작해 줘", machine)
    assert obey("멈춰", machine, 2) == STOPPED
    assert obey("밤 탈수 시작해 줘", machine, 2) == "'밤 탈수'를 이어서 돌려요."
    assert (machine.course, machine.run.playing) == (MINE, True)


def test_value_can_be_set_after_the_run_is_done(home):
    machine = running(home)
    machine.press("done")
    assert obey("60도", machine) == "온도를 60도로 맞췄어요."
    assert (machine.temp, machine.run) == (60, None)


@pytest.mark.parametrize("text", ["탈수 1,200", "탈수 1,200으로 맞춰 줘", "탈수를 1,200 rpm으로 바꿔 줘"])
def test_number_written_with_a_comma_is_one_number(home, text):
    machine = Machine(home, spin=800)
    assert obey(text, machine) == "탈수를 1200으로 맞췄어요."
    assert machine.spin == 1200


def test_comma_between_orders_still_parts_them_next_to_such_a_number(home):
    machine = Machine(home)
    assert obey("60도, 탈수 1,000, 시작해", machine) == f"온도를 60도로 맞췄어요. 탈수를 1000으로 맞췄어요. {STARTED}"
    assert work(machine) == ["세탁 60도", "헹굼 2번", "탈수 1000"]


@pytest.mark.parametrize("shape", ["{}도", "탈수 {}", "헹굼 {}번"])
def test_endless_number_is_refused_like_any_value_past_the_limit(home, shape):
    assert "사이로만 맞출 수 있어요" in ignored(shape.format("9" * 5000), Machine(home))


def test_number_with_noughts_in_front_is_still_that_number(home):
    machine = Machine(home)
    assert obey("0" * 5000 + "60도", machine) == "온도를 60도로 맞췄어요."
    assert machine.temp == 60


def test_setting_a_value_does_not_quietly_swap_my_feature_for_standard(home):
    put(home, "밤 탈수")
    machine = Machine(home, power=True, course=MINE)
    said = ignored("60도로 맞춰 줘", machine)  # 내 기능이 그대로 골라져 있고 값도 그대로다
    assert said == machine.press("temp") == "'밤 탈수'는 지금은 세탁을 하지 않아 온도를 맞출 수 없어요."


def test_value_said_for_my_feature_is_set_on_the_body_for_one_run(home):
    put(home, "밤 탈수")
    machine = Machine(home, power=True, course=MINE)
    assert obey("탈수 1000으로 맞춰 줘", machine) == "이번 한 번은 탈수를 1000으로 돌려요. 기능이 정한 값보다 본체에서 맞춘 값이 먼저예요."
    assert (machine.course, machine.hand, machine.spin) == (MINE, {"spin": 1000}, 1200)  # 기본 코스의 값은 그대로다
    assert obey("시작해 줘", machine) == "'밤 탈수'를 시작했어요." and "탈수 1000" in work(machine)


def test_value_said_before_naming_my_feature_goes_to_that_feature(home):
    put(home, "밤 탈수")
    machine = Machine(home)
    said = obey("탈수 600으로 맞추고 밤 탈수 돌려 줘", machine)
    assert said.startswith("이번 한 번은 탈수를 600으로 돌려요.") and "탈수 600" in work(machine)
    assert (machine.course, machine.spin) == (MINE, 1200)


@pytest.mark.parametrize(
    "course, text, button",
    [("spin-only", "60도로 맞춰 줘", "temp"), ("rinse-spin", "온도 60도", "temp"), ("spin-only", "헹굼 세 번", "rinse")],
)
def test_value_the_chosen_course_does_not_use_gets_the_answer_of_its_button(home, course, text, button):
    machine = Machine(home, power=True, course=course)
    said = ignored(text, machine)  # 보이지 않는 값을 몰래 바꾸고 맞췄다고 하지 않는다
    assert said == machine.press(button) and "맞출 수 없어요" in said


def test_value_that_cannot_be_set_leaves_the_power_off(home):
    assert "맞출 수 없어요" in ignored("60도로 맞춰 줘", Machine(home, course="spin-only"))


def test_reply_does_not_promise_a_spin_the_course_will_not_do(home):
    machine = Machine(home)
    said = obey("섬세 코스로 바꾸고 탈수 1400으로 맞추고 시작해 줘", machine)
    assert said == "'섬세'를 골랐어요. '섬세' 코스는 탈수를 600까지만 해서 1400으로 맞출 수 없어요. 더 세게 하려면 다른 코스를 골라 주세요."
    assert (machine.course, machine.spin, machine.run) == ("delicate", 1200, None)  # 맞추지 못했으니 시작도 하지 않는다
    assert machine.snapshot()["panel"]["values"].endswith("탈수 600")


@pytest.mark.parametrize("spin", [400, 600])
def test_spin_the_course_can_do_is_set_and_used(home, spin):
    machine = Machine(home)
    assert obey(f"섬세 코스로 바꾸고 탈수 {spin}으로 맞추고 시작해 줘", machine) == f"'섬세'를 골랐어요. 탈수를 {spin}으로 맞췄어요. '섬세'를 시작했어요."
    assert work(machine)[-1] == f"탈수 {spin}"


def test_particle_after_a_number_fits_how_it_is_read(home):
    assert obey("탈수 1001", Machine(home)) == "탈수를 1001로 맞췄어요."


# 값을 맞추고 같은 말 안에서 코스를 고를 때: 값은 그 코스가 쓴다


@pytest.mark.parametrize(
    "text, course, button",
    [
        ("60도로 맞추고 밤 탈수 돌려 줘", MINE, "temp"),
        ("헹굼 5번으로 맞추고 탈수 코스 돌려 줘", "spin-only", "rinse"),
        ("헹굼 세 번, 탈수 돌려 줘", "spin-only", "rinse"),
        ("60도로 맞추고 헹굼 탈수 돌려 줘", "rinse-spin", "temp"),
        ("60도로 맞추고 탈수 코스로 바꿔 줘", "spin-only", "temp"),
        ("60도, 탈수 800, 밤 탈수 고르고 시작해 줘", MINE, "temp"),
    ],
)
def test_value_the_course_named_after_it_will_not_use_is_refused_by_the_button_of_that_course(home, text, course, button):
    put(home, "밤 탈수")
    said = ignored(text, Machine(home))  # 맞췄다고 해 놓고 다르게 돌지 않는다. 맞추지도, 코스를 바꾸지도, 돌리지도 않는다
    assert said == Machine(home, power=True, course=course).press(button) and "맞췄어요" not in said


def test_spin_the_course_named_after_it_cannot_do_is_refused_before_anything_changes(home):
    said = ignored("탈수 1400으로 맞추고 섬세 코스로 바꾸고 시작해 줘", Machine(home))
    assert said == "'섬세' 코스는 탈수를 600까지만 해서 1400으로 맞출 수 없어요. 더 세게 하려면 다른 코스를 골라 주세요."


@pytest.mark.parametrize(
    "text, reply, steps",
    [
        ("60도로 맞추고 표준 돌려 줘", f"온도를 60도로 맞췄어요. {STARTED}", ["세탁 60도", "헹굼 2번", "탈수 1200"]),
        ("헹굼 3번, 탈수 800, 시작", f"헹굼을 3번으로 맞췄어요. 탈수를 800으로 맞췄어요. {STARTED}", ["세탁 40도", "헹굼 3번", "탈수 800"]),
        ("탈수 600으로 맞추고 섬세 돌려 줘", "탈수를 600으로 맞췄어요. '섬세'를 시작했어요.", ["세탁 40도", "헹굼 2번", "탈수 600"]),
        ("헹굼 세 번 하고 표준 돌려 줘", f"헹굼을 3번으로 맞췄어요. {STARTED}", ["세탁 40도", "헹굼 3번", "탈수 1200"]),
        ("헹굼 세 번 하고 시작해 줘", f"헹굼을 3번으로 맞췄어요. {STARTED}", ["세탁 40도", "헹굼 3번", "탈수 1200"]),
    ],
)
def test_value_the_course_named_after_it_uses_is_set_and_used(home, text, reply, steps):
    machine = Machine(home)
    assert obey(text, machine) == reply
    assert work(machine) == steps


def test_value_is_put_to_the_course_named_in_the_same_breath_not_to_the_one_chosen_now(home):
    machine = Machine(home, power=True, course="spin-only")  # 지금 고른 탈수 코스는 온도를 쓰지 않는다. 그래도 이 말의 60도는 표준이 쓴다
    assert obey("60도로 맞추고 표준 돌려 줘", machine) == f"온도를 60도로 맞췄어요. {STARTED}"
    assert work(machine)[0] == "세탁 60도"


def test_value_said_after_the_start_is_put_to_the_course_chosen_then(home):
    machine = Machine(home)
    assert obey("표준 돌려 줘, 60도로 맞춰 줘", machine) == f"{STARTED} {BUSY}"  # 이미 도는 표준에 하는 말이다
    assert (machine.temp, work(machine)[0]) == (40, "세탁 40도")


@pytest.mark.parametrize("text", ["헹굼 세 번 하고 탈수 돌려 줘", "헹굼 세 번 하고 밤 탈수 돌려 줘", "60도 하고 탈수 돌려 줘", "헹굼 2번 하고 탈수 코스로 바꿔 줘"])
def test_work_the_course_named_after_it_does_not_do_is_a_wish_for_a_new_feature(home, text):
    put(home, "밤 탈수")
    assert ignored(text, Machine(home)) is None  # 헹구고 나서 탈수하라는, 버튼에 없는 일을 바라는 말이다


@pytest.mark.parametrize("chosen", ["normal", "delicate", "spin-only", "rinse-spin", MINE])
def test_value_said_to_be_set_is_the_one_the_run_uses(home, chosen):
    put(home, "밤 탈수")
    values = [("60도로 맞추고", "세탁 60도"), ("헹굼 4번으로 바꾸고", "헹굼 4번"), ("탈수 800으로 맞추고", "탈수 800"), ("탈수 500,", "탈수 500")]
    for value, step in values:
        for course in ["표준", "섬세", "탈수", "헹굼+탈수", "밤 탈수"]:
            for order in [f"{value} {course} 돌려 줘", f"{value} {course} 코스로 바꾸고 시작해 줘"]:
                machine = Machine(home, power=True, course=chosen)
                before = look(machine)
                said = obey(order, machine)
                if "맞췄어요" in said or "이번 한 번은" in said:  # 내 기능에는 이번 한 번만 쓸 값으로 맞춘다
                    assert step in work(machine), order
                else:
                    assert look(machine) == before, order  # 맞추지 못했으면 코스도 그대로고 돌지도 않는다


# 코스 고르기


@pytest.mark.parametrize(
    "text, course",
    [
        ("섬세 코스로 바꿔 줘", "delicate"),
        ("섬세로 바꿔 줘", "delicate"),
        ("섬세 코스 골라 줘", "delicate"),
        ("탈수 코스로", "spin-only"),
        ("탈수 코스 켜 줘", "spin-only"),
        ("헹굼+탈수로 바꿔 줘", "rinse-spin"),
        ("헹굼 + 탈수 코스", "rinse-spin"),
    ],
)
def test_built_in_course_is_chosen_by_name(home, text, course):
    machine = Machine(home)
    assert obey(text, machine) is not None
    assert (machine.course, machine.run) == (course, None)


@pytest.mark.parametrize(
    "text, steps",
    [
        ("표준 돌려 줘", STANDARD),
        ("섬세 코스로 시작해 줘", ["세탁 40도", "헹굼 2번", "탈수 600"]),
        ("헹굼+탈수 돌려 줘", ["헹굼 2번", "탈수 1200"]),
        ("탈수 시작", ["탈수 1200"]),
    ],
)
def test_built_in_course_is_started_by_name(home, text, steps):
    machine = Machine(home)
    assert obey(text, machine) is not None
    assert (machine.run.playing, work(machine)) == (True, steps)


@pytest.mark.parametrize("text", ["탈수", "표준", "섬세", "헹굼+탈수", "헹굼 탈수", "탈수해 줘", "탈수 해 줘", "탈수요"])
def test_only_the_name_of_a_built_in_course_is_not_an_order(home, text):
    assert ignored(text, Machine(home)) is None


@pytest.mark.parametrize("text", ["탈수해", "탈수 해", "탈수를 해 줘", "헹굼+탈수를 해 줘", "표준을", "섬세해"])
def test_course_name_without_a_choosing_word_is_not_an_order(home, text):
    assert ignored(text, Machine(home)) is None


@pytest.mark.parametrize("text", ["헹굼 탈수 코스로 바꿔 줘", "헹굼탈수 돌려 줘", "헹굼 플러스 탈수 코스로 바꿔 줘", "헹굼과 탈수 돌려 줘", "헹굼, 탈수 코스"])
def test_rinse_and_spin_course_is_chosen_by_voice(home, text):
    machine = Machine(home)
    obey(text, machine)
    assert machine.course == "rinse-spin"


@pytest.mark.parametrize(
    "text, reply",
    [("섬세 코스로 바꿔 줘", "'섬세'를 골랐어요."), ("탈수 돌려 줘", "'탈수'를 시작했어요."), ("표준 골라 줘", "'표준'을 골랐어요."), ("헹굼+탈수로 바꿔 줘", "'헹굼+탈수'를 골랐어요.")],
)
def test_reply_uses_the_particle_that_fits_the_name(home, text, reply):
    assert obey(text, Machine(home)) == reply


@pytest.mark.parametrize("text", ["밤 탈수 골라 줘", "밤탈수로 바꿔 줘", "밤 탈수 기능 켜 줘", "밤  탈 수 코스", "밤 탈수", "밤탈수"])
def test_my_feature_is_chosen_by_name_with_or_without_spaces(home, text):
    put(home, "밤 탈수")
    machine = Machine(home)
    assert obey(text, machine) is not None
    assert (machine.course, machine.run) == (MINE, None)


@pytest.mark.parametrize("text", ["밤 탈수해", "밤 탈수 해 줘", "밤 탈수를 해 줘", "밤 탈수요", "밤 탈수를"])
def test_my_feature_is_chosen_the_same_however_its_name_is_ended(home, text):
    put(home, "밤 탈수")
    machine = Machine(home)
    assert obey(text, machine) == "'밤 탈수'를 골랐어요."
    assert (machine.course, machine.run) == (MINE, None)


@pytest.mark.parametrize("text", ["밤 탈수 돌려 줘", "밤탈수 시작해 줘", "밤 탈수 기능으로 시작"])
def test_my_feature_is_started_by_name(home, text):
    put(home, "밤 탈수")
    machine = Machine(home)
    assert obey(text, machine) is not None
    assert (machine.run.title, work(machine)) == ("밤 탈수", ["탈수 400"])


@pytest.mark.parametrize("title", ["밤에는 살살, 아침엔 세게", "아침~저녁 탈수", "울 코스 2.0", "빨래 끝!"])
def test_my_feature_with_punctuation_in_its_name_is_started_by_name(home, title):
    put(home, title)
    machine = Machine(home)
    obey(f"{title} 돌려 줘", machine)
    assert machine.run and machine.run.title == title


@pytest.mark.parametrize(
    "title",
    [
        "밤에는 살살, 아침에 마저 탈수", "평일엔 조용히, 주말엔 소리 켜기", "탈수 후 안 꺼내면 뒤집어 주기", "살살 빨아 주세요.", "전원 켜고 탈수",
        "헹굼하고 탈수", "문 닫고 시작", "그리고", "빨래", "세탁기", "전원", "문", "지금", "정지", "잠깐만", "시작", "되돌려", "60도", "탈수 800", "1,200",
        "표준 코스", "A+", "(울) 전용", "울/니트", "줘",
    ],
)  # fmt: skip
def test_the_sentence_the_phone_offers_starts_that_feature(home, title):
    put(home, title)
    machine = Machine(home)
    named = f"'{title}'"
    assert obey(f"{title} 시작해 줘", machine) == f"{josa(named, '을/를')} 시작했어요."
    assert (machine.course, machine.run.title, machine.run.playing) == (MINE, title, True)


@pytest.mark.parametrize(
    "title, heard",
    [
        ("밤에는 살살, 아침엔 세게", "밤에는 살살 아침엔 세게 돌려 줘"),
        ("아침~저녁 탈수", "아침 저녁 탈수 시작해 줘"),
        ("빨래 끝!", "빨래끝 돌려 줘"),
        ("면+울", "면 플러스 울 돌려 줘"),
        ("(울) 전용", "울 전용 시작"),
    ],
)
def test_my_feature_is_started_by_its_name_as_it_sounds(home, title, heard):
    put(home, title)
    machine = Machine(home)
    obey(heard, machine)  # 쉼표나 괄호는 마이크로 들리지 않는다
    assert machine.run and machine.run.title == title


@pytest.mark.parametrize("text, title", [("헹굼 탈수 시작해 줘", "헹굼 탈수"), ("헹굼탈수 시작해 줘", "헹굼 탈수"), ("헹굼+탈수 시작해 줘", "헹굼+탈수")])
def test_my_feature_that_sounds_like_a_built_in_course_is_told_apart_by_its_spelling(home, text, title):
    put(home, "헹굼 탈수")
    machine = Machine(home)
    obey(text, machine)
    assert machine.run.title == title


def test_name_that_holds_a_joining_word_does_not_start_another_course(home):
    put(home, "전원 켜고 탈수")
    machine = Machine(home)
    assert obey("전원 켜고 탈수 돌려 줘", machine) == "'전원 켜고 탈수'를 시작했어요."
    assert machine.run.title == "전원 켜고 탈수"


def test_name_that_holds_a_joining_word_still_lets_those_words_be_orders(home):
    put(home, "전원 켜고 탈수")
    machine = Machine(home)
    assert obey("전원 켜고 탈수 800으로 맞춰 줘", machine) == "전원을 켰어요. 탈수를 800으로 맞췄어요."
    assert (machine.course, machine.spin) == ("normal", 800)


@pytest.mark.parametrize("text", ["문 닫고 시작해 줘", "문 닫고 시작", "지금 문 닫고 시작해 주세요"])
def test_feature_named_like_a_common_order_does_not_take_that_order_away(home, text):
    put(home, "문 닫고 시작")
    machine = Machine(home, door_open=True)
    assert obey(text, machine) == f"문을 닫았어요. {STARTED}"  # 문을 닫고 시작하라는 말이다. 그 이름의 기능을 고르라는 말이 아니다
    assert (machine.door_open, machine.course, machine.run.title) == (False, "normal", "표준")


@pytest.mark.parametrize("text", ["문 닫고 시작 기능 골라 줘", "문 닫고 시작 코스로 바꿔 줘", "문 닫고 시작 기능"])
def test_feature_named_like_a_common_order_is_still_chosen_when_called_a_feature(home, text):
    put(home, "문 닫고 시작")
    machine = Machine(home, door_open=True)
    assert obey(text, machine) == "'문 닫고 시작'을 골랐어요."
    assert (machine.door_open, machine.course, machine.run) == (True, MINE, None)


def test_name_that_is_not_an_order_when_parted_is_still_chosen_by_the_name_alone(home):
    put(home, "밤에는 살살, 아침엔 세게")
    machine = Machine(home)
    assert obey("밤에는 살살, 아침엔 세게", machine) == "'밤에는 살살, 아침엔 세게'를 골랐어요."
    assert machine.course == MINE


@pytest.mark.parametrize("title", ["정지", "멈춤", "그만", "잠깐만"])
def test_feature_named_like_a_stop_word_does_not_take_the_stop_away(home, title):
    put(home, title)
    machine = running(home)
    assert obey(title, machine, 30) == STOPPED
    assert machine.run.washer.state == "PAUSE"


@pytest.mark.parametrize("title", ["", "!!!", "+", "~ ,"])
@pytest.mark.parametrize("text", ["골라 줘", "코스로 바꿔 줘", "기능", "해"])
def test_feature_without_a_name_does_not_turn_scraps_into_orders(home, title, text):
    put(home, title)
    assert ignored(text, Machine(home)) is None


@pytest.mark.parametrize(
    "text, title",
    [("표준 플러스 돌려 줘", "표준 플러스"), ("표준플러스로 시작해 줘", "표준 플러스"), ("표준 돌려 줘", "표준"), ("표준 코스로 시작해 줘", "표준")],
)
def test_my_feature_named_after_a_built_in_course_is_told_apart(home, text, title):
    put(home, "표준 플러스")
    machine = Machine(home)
    obey(text, machine)
    assert machine.run.title == title


def test_my_feature_cannot_take_the_name_of_a_built_in_course(home):
    put(home, "탈수")
    machine = Machine(home)
    assert ignored("탈수", machine) is None
    obey("탈수 돌려 줘", machine)
    assert (machine.course, work(machine)) == ("spin-only", ["탈수 1200"])


def test_name_with_regex_letters_is_read_letter_by_letter(home):
    put(home, "[가-힣]+ (울) *^$")
    machine = Machine(home)
    assert ignored("밤 돌려 줘", machine) is None
    obey("[가-힣]+ (울) *^$ 돌려 줘", machine)
    assert (machine.course, machine.run.playing) == (MINE, True)


@pytest.mark.parametrize("text", ["밤 탈수 고쳐 줘", "밤 탈수 지워 줘", "밤 탈수 꺼 줘", "밤 탈수 800으로", "밤 탈수 더 조용하게 해 줘", "밤 탈수 끝나면 알려 줘"])
def test_wanting_my_feature_changed_is_not_an_order(home, text):
    put(home, "밤 탈수")
    assert ignored(text, Machine(home)) is None


# 여러 말을 이어서


@pytest.mark.parametrize(
    "text, reply",
    [
        ("60도로 맞추고 시작해 줘", f"온도를 60도로 맞췄어요. {STARTED}"),
        ("전원 켜고 문 열어 줘", "전원을 켰어요. 문을 열었어요."),
        ("문 열고 전원 켜 줘", "문을 열었어요. 전원을 켰어요."),
        ("전원 끄고 문 열어 줘", "이미 꺼져 있어요. 문을 열었어요."),
        ("전원 켜, 표준 골라, 시작해", f"전원을 켰어요. '표준'을 골랐어요. {STARTED}"),
        ("문 열어 줘 그리고 전원 켜 줘", "문을 열었어요. 전원을 켰어요."),
        ("표준 고르고 헹굼 세 번으로 바꾸고 문 닫아 줘", "'표준'을 골랐어요. 헹굼을 3번으로 맞췄어요. 문이 이미 닫혀 있어요."),
    ],
)
def test_orders_joined_together_run_in_that_order(home, text, reply):
    assert obey(text, Machine(home)) == reply


def test_close_the_door_then_start(home):
    machine = Machine(home, door_open=True)
    assert obey("문 닫고 시작해 줘", machine) == f"문을 닫았어요. {STARTED}"
    assert machine.run.playing


def test_stop_then_open_the_door(home):
    machine = running(home)
    assert obey("멈춰, 문 열어 줘", machine, 30).endswith("문을 열었어요.")
    assert (machine.run.washer.state, machine.door_open) == ("PAUSE", True)


def test_chain_stops_at_a_value_past_the_limit(home):
    assert ignored("120도로 맞추고 시작해 줘", Machine(home)).endswith("다시 말해 주세요.")


def test_chain_keeps_what_was_done_before_the_refusal(home):
    machine = Machine(home)
    assert obey("60도로 맞추고 탈수 2000으로 맞추고 시작해 줘", machine).startswith("온도를 60도로 맞췄어요. 200에서 1400")
    assert (machine.temp, machine.spin, machine.run) == (60, 1200, None)


def test_chain_stops_at_an_order_refused_while_running(home):
    assert ignored("60도로 맞추고 전원 꺼 줘", running(home), 30) == BUSY


def test_chain_stops_when_the_door_is_open(home):
    machine = Machine(home, door_open=True)
    assert obey("시작해, 60도로 맞춰 줘", machine) == DOOR_OPEN
    assert (machine.temp, machine.run) == (40, None)


def test_chain_stops_when_there_is_nothing_to_undo(home):
    assert ignored("되돌려 줘, 시작해 줘", Machine(home)) == NOTHING_TO_UNDO


def test_chain_stops_when_the_door_is_locked(home):
    assert ignored("문 열고 전원 꺼 줘", running(home), 30) == LOCKED


def test_chain_stops_when_my_feature_cannot_be_run(home):
    put(home, "밤 탈수")
    spoil(home)
    machine = Machine(home)
    assert obey("밤 탈수 돌려 줘, 문 열어 줘", machine) == CHANGED
    assert not machine.door_open


def test_chain_goes_on_after_an_undo_that_worked(home):
    put(home, "살살 빨아 주세요.", "soft-wash")
    put(home, "밤 탈수")
    machine = Machine(home)
    assert obey("되돌려 줘, 시작해 줘", machine) == f"{undone('살살 빨아 주세요.')} {STARTED}"
    assert machine.run is not None


@pytest.mark.parametrize("text", ["60도로 맞추고, 시작해 줘", "전원 켜고, 문 닫고, 시작해", "60도로 하고 시작해 줘", "60도로 설정하고 시작해 줘"])
def test_orders_joined_with_a_comma_after_and_or_with_do_are_understood(home, text):
    machine = Machine(home)
    obey(text, machine)
    assert machine.run and machine.run.playing


def test_stop_and_open_the_door_in_one_breath(home):
    machine = running(home)
    assert obey("멈추고 문 열어 줘", machine, 30) == f"{STOPPED} 문을 열었어요."
    assert (machine.run.washer.state, machine.door_open) == ("PAUSE", True)


def test_order_said_twice_in_a_row_is_done_once(home):
    assert obey("전원 켜, 전원 켜 줘, 문 열어, 문 열어!", Machine(home)) == "전원을 켰어요. 문을 열었어요."


@pytest.mark.parametrize(
    "text, reply",
    [
        ("전원 켜! 문 열어!", "전원을 켰어요. 문을 열었어요."),
        ("60도로 맞춰 줘. 그리고 시작해 줘.", f"온도를 60도로 맞췄어요. {STARTED}"),
        ("문 닫아 줘? 시작해 줘", f"문이 이미 닫혀 있어요. {STARTED}"),
        ("탈수 1,200. 헹굼 3번.", "탈수를 1200으로 맞췄어요. 헹굼을 3번으로 맞췄어요."),
    ],
)
def test_orders_said_as_separate_sentences_run_in_that_order(home, text, reply):
    assert obey(text, Machine(home)) == reply


@pytest.mark.parametrize("text", ["전원 켜 줘. 끝나면 알려 줘.", "문 열어! 빨래 꺼내 줘!", "시작해 줘... 아니다"])
def test_order_followed_by_a_sentence_not_known_does_none_of_it(home, text):
    assert ignored(text, Machine(home)) is None


def test_feature_with_a_comma_in_its_name_can_stand_anywhere_in_a_chain(home):
    put(home, "밤에는 살살, 아침엔 세게")
    machine = Machine(home, door_open=True)
    said = obey("문 닫고 밤에는 살살, 아침엔 세게 고르고, 시작해 줘", machine)
    assert said == "문을 닫았어요. '밤에는 살살, 아침엔 세게'를 골랐어요. '밤에는 살살, 아침엔 세게'를 시작했어요."
    assert machine.run.title == "밤에는 살살, 아침엔 세게"


@pytest.mark.parametrize("text", ["밤에는 살살, 아침엔 세게 고르고 끝나면 알려 줘", "밤에는 살살, 아침엔 더 세게 돌려 줘", "밤에는 살살, 시작해 줘"])
def test_wish_that_begins_like_the_name_of_my_feature_does_none_of_it(home, text):
    put(home, "밤에는 살살, 아침엔 세게")
    assert ignored(text, Machine(home)) is None


# 새 기능을 바라는 말


@pytest.mark.parametrize("text", WISHES)
def test_wish_for_a_new_feature_is_not_an_order(home, text):
    put(home, "밤 탈수")
    assert ignored(text, Machine(home)) is None


@pytest.mark.parametrize(
    "text",
    ["밤 10시 넘으면 멈춰 줘", "끝나면 문 열어 줘", "빨래 끝나면 전원 꺼 줘", "10분 뒤에 멈춰 줘", "문 열리면 전원 꺼 줘", "멈췄다가 5분 뒤에 다시 시작해 줘"],
)
def test_wish_that_holds_an_order_leaves_a_running_washer_alone(home, text):
    assert ignored(text, running(home), 30) is None


@pytest.mark.parametrize(
    "text",
    [
        "전원 켜고 밤에는 살살 탈수해 줘",
        "문 열어 줘, 그리고 끝나면 알려 줘",
        "60도로 맞추고 30분만 돌려 줘",
        "밤에는 살살 탈수해 줘, 시작해 줘",
        "표준 고르고 헹굼 한 번 더 해 줘",
        "시작해 멈춰",
    ],
)
def test_order_mixed_with_a_wish_does_none_of_it(home, text):
    assert ignored(text, Machine(home)) is None


def test_undo_mixed_with_a_wish_takes_nothing_out(home):
    put(home, "밤 탈수")
    assert ignored("되돌려 줘, 그리고 밤에는 살살 탈수해 줘", Machine(home)) is None


def test_what_is_not_an_order_writes_nothing(home):
    assert obey("밤에는 살살 탈수해 줘", Machine(home)) is None
    assert not home.exists()


@pytest.mark.parametrize("text", ["", "   ", "\n", "?!", ",,,", "그리고", "줘", "해 주세요", "😀", "ㅋㅋㅋ", "시작해 😀"])
def test_empty_or_odd_input_is_not_an_order(home, text):
    assert ignored(text, Machine(home)) is None


@pytest.mark.parametrize("text", ["시작하지 마", "문 열지 마", "전원 끄지 마", "되돌리지 마", "멈추지 말고 계속 돌려 줘"])
def test_do_not_is_not_an_order(home, text):
    assert ignored(text, running(home), 30) is None


@pytest.mark.parametrize(
    "text",
    ["40.5도", "30~40도", "-5도", "헹굼 두세 번", "헹굼 2.5번", "탈수 800~1000", "탈수 800으로 5분", "40도 30분", "40,60도", "탈수 1,2000", "탈수 12,00"],
)
def test_value_that_is_not_one_plain_number_is_not_an_order(home, text):
    assert ignored(text, Machine(home)) is None


@pytest.mark.parametrize(
    "head, piece, tail",
    [
        ("", "시작", ""),
        ("문", " ", "열어"),
        ("물 ", "온도 ", "40도"),
        ("헹굼 ", "세 ", "번"),
        ("탈수 ", "1 ", "으로"),
        ("밤 탈수 ", "코스 ", "돌려"),
        ("", ",", ""),
        ("", "그리고", ""),
        ("", "켜고 ", ""),
        ("", "해 줘 ", ""),
        ("", "😀", ""),
        ("", "멈춰, ", ""),
        ("", "지금 ", "시작해"),
        ("밤", ", ", "탈수 돌려"),
        ("", "밤 탈수, ", ""),
        ("", "밤 탈수 켜고 ", ""),
        ("탈수 1", ",000", ""),
        ("", "하고 ", ""),
        ("", "멈춰 ", "살살"),  # 거듭 말한 멈춤 뒤에 모르는 말이 붙어도 헤매지 않는다
        ("", "그만 해 ", "x"),
        ("", "잠깐", "만요 좀 더"),
        ("멈춰", "!", "x"),  # 문장의 끝을 찾다가 헤매지 않는다
        ("", "멈춰! ", "x"),
        ("", "멈춰. ", "물이 새"),
        ("", "빨리 ", "x"),
        ("멈춰 ", "세탁 ", "멈춰"),
        ("멈춰", " 요", "x"),
        ("", "되돌려, ", ""),
        ("", "60도 하고 ", "탈수 돌려"),
    ],
)
def test_long_input_is_answered_at_once(home, head, piece, tail):
    put(home, "밤 탈수")
    machine = Machine(home)
    begin = time.perf_counter()
    obey(head + piece * 20000 + tail, machine)
    assert time.perf_counter() - begin < 2


@pytest.mark.parametrize("piece", ["멈춰! ", "빨리 ", "멈춰 ", "잠깐만, "])
def test_long_input_is_answered_at_once_while_the_washer_turns(home, piece):
    machine = running(home)
    begin = time.perf_counter()
    obey(piece * 20000 + "x", machine, 30)
    assert time.perf_counter() - begin < 2


@pytest.mark.parametrize("title", ["면+++울", "면 + + + 울", "면+++++++++울", "a+b+c+d+e+f"])
def test_name_with_pluses_in_a_row_does_not_slow_the_answer_to_a_long_input(home, title):
    put(home, title)
    machine = Machine(home)
    first = title[0]
    texts = [first + "!" * 398 + "x", first + " !" * 199 + "x", first + "_" * 398 + "x", first + " 플러스" * 99 + " x", first + "+ " * 199 + "x"]
    for text in texts:  # 휴대폰이 받는 가장 긴 말(400자)이다
        took = []
        for _ in range(3):  # 다른 일로 컴퓨터가 잠깐 바쁜 것과 가리려고 세 번 재어 가장 빠른 것을 본다
            begin = time.perf_counter()
            assert obey(text, machine) is None
            took.append(time.perf_counter() - begin)
        assert min(took) < 0.5, text


def test_my_feature_with_pluses_in_a_row_is_still_started_by_name(home):
    put(home, "면+++울")
    machine = Machine(home)
    assert obey("면+++울 시작해 줘", machine) == "'면+++울'을 시작했어요."
    assert obey("면 플러스 플러스 플러스 울 돌려 줘", Machine(home)) == "'면+++울'을 시작했어요."
    assert obey("면 울 돌려 줘", Machine(home)) == "'면+++울'을 시작했어요."


# 되돌리기


def test_undo_with_nothing_installed_is_refused(home):
    assert ignored("되돌려 줘", Machine(home)) == NOTHING_TO_UNDO


@pytest.mark.parametrize(
    "text",
    ["되돌려", "되돌려줘", "방금 거 되돌려 줘", "업데이트를 되돌려 줘", "마지막 기능 되돌려 줘", "지난 설치 되돌려", "방금 것을 되돌려 주세요.", "방금 넣은 기능 되돌려 줘", "되돌리기", "되돌리기 해"],
)
def test_every_way_of_saying_undo(home, text):
    put(home, "밤 탈수")
    assert obey(text, Machine(home)) == undone()
    assert read_setup(home).features == ()


def test_undo_reply_ends_with_a_full_stop_like_the_others(home):
    put(home, "밤 탈수")
    assert obey("되돌려 줘", Machine(home)).endswith(".")


def test_undo_takes_out_one_feature_at_a_time(home):
    put(home, "가 기능", "first")
    put(home, "나 기능", "second")
    machine = Machine(home)
    assert obey("되돌려 줘", machine) == undone("가 기능")
    assert obey("되돌려 줘", machine) == undone()
    assert ignored("되돌려 줘", machine) == NOTHING_TO_UNDO


def test_feature_taken_out_is_no_longer_chosen_or_known_by_name(home):
    put(home, "밤 탈수")
    machine = Machine(home, power=True, course=MINE)
    obey("되돌려 줘", machine)
    assert machine.course == "normal"
    assert ignored("밤 탈수 돌려 줘", machine) is None


@pytest.mark.parametrize("text", ["되돌려 줘, 되돌려 줘", "되돌리고 되돌려 줘", "되돌려 줘. 되돌려 줘.", "되돌려 줘 그리고 방금 거 되돌려 줘"])
def test_undo_said_twice_takes_out_two(home, text):
    put(home, "가 기능", "first")
    put(home, "나 기능", "second")
    put(home, "다 기능", "third")
    assert obey(text, Machine(home)) == f"{undone('가 기능', '나 기능')} {undone('가 기능')}"  # 거듭한 다른 말과 달리 한 번으로 줄이지 않는다
    assert [feature.title for feature in read_setup(home).features] == ["가 기능"]


def test_undo_said_more_times_than_there_are_features_stops_when_none_is_left(home):
    put(home, "가 기능", "first")
    put(home, "나 기능", "second")
    machine = Machine(home)
    assert obey("되돌려 줘, 되돌려 줘, 되돌려 줘, 문 열어 줘", machine) == f"{undone('가 기능')} {undone()} {NOTHING_TO_UNDO}"
    assert (read_setup(home).features, machine.door_open) == ((), False)


def test_orders_other_than_undo_said_twice_are_still_done_once(home):
    machine = running(home)
    assert obey("멈춰, 멈춰 줘, 문 열어, 문 열어 줘, 전원 꺼, 전원 꺼 줘", machine, 30) == f"{STOPPED} 문을 열었어요. 전원을 꺼서 하던 일을 그만뒀어요."


def test_undo_is_refused_when_the_washer_is_not_as_the_customer_saw_it(home):
    put(home, "밤 탈수")
    seen = read_setup(home).number
    put(home, "아침 탈수", "morning")  # 고객이 보던 화면에는 없던 기능이다
    said = ignored("되돌려 줘, 문 열어 줘", Machine(home), seen=seen)  # 아무것도 빼지 않고, 뒤의 말도 하지 않는다
    assert said == STALE


def test_undo_goes_through_when_the_washer_is_as_the_customer_saw_it(home):
    put(home, "밤 탈수")
    machine = Machine(home)
    assert obey("되돌려 줘, 문 열어 줘", machine, seen=read_setup(home).number) == f"{undone()} 문을 열었어요."
    assert (read_setup(home).features, machine.door_open) == ((), True)


def test_what_the_customer_saw_is_held_against_the_first_undo_only(home):
    put(home, "가 기능", "first")
    put(home, "나 기능", "second")
    seen = read_setup(home).number  # 두 번째 되돌리기가 만나는 세탁기는 이 말이 스스로 바꿔 놓은 것이다
    assert obey("되돌려 줘, 되돌려 줘", Machine(home), seen=seen) == f"{undone('가 기능')} {undone()}"
    assert read_setup(home).features == ()


def test_what_the_customer_saw_matters_to_undo_alone(home):
    put(home, "밤 탈수")
    stale = read_setup(home).number - 1
    machine = Machine(home)
    assert obey("문 열고 전원 켜 줘", machine, seen=stale) == "문을 열었어요. 전원을 켰어요."
    assert ignored("전원 끄고 되돌려 줘", Machine(home), seen=stale) == f"이미 꺼져 있어요. {STALE}"


@pytest.mark.parametrize("text", ["되돌려 줘, 밤 탈수 돌려 줘", "되돌리고 밤 탈수 시작해", "되돌려 줘, 밤 탈수 골라 줘"])
def test_order_after_an_undo_cannot_run_the_feature_just_taken_out(home, text):
    put(home, "밤 탈수")
    machine = Machine(home)
    said = obey(text, machine)  # 없어진 기능 대신 표준 코스를 돌리지 않는다
    assert said == f"{undone()} '밤 탈수'는 이제 세탁기에 없어요. 다른 코스를 말해 주세요."
    assert (machine.course, machine.run, read_setup(home).features) == ("normal", None, ())


def test_order_after_an_undo_can_run_a_feature_that_is_still_there(home):
    put(home, "가 기능", "first")
    put(home, "나 기능", "second")
    machine = Machine(home)
    assert obey("되돌리고 가 기능 시작해", machine) == f"{undone('가 기능')} '가 기능'을 시작했어요."
    assert machine.run.title == "가 기능"


@pytest.mark.parametrize("ready, reply", [(running, "도는 중에는 되돌릴 수 없어요."), (paused, "멈춰 둔 일이 있어 되돌릴 수 없어요.")])
def test_undo_is_refused_while_busy(home, ready, reply):
    put(home, "밤 탈수")
    machine = ready(home)
    assert ignored("되돌려 줘", machine, 30).startswith(reply)
    assert "멈춤을 눌러" not in obey("되돌려 줘", machine, 30)


# 할 수 없는 때


def test_start_with_the_door_open_is_refused(home):
    assert ignored("시작해", Machine(home, power=True, door_open=True)) == DOOR_OPEN


def test_door_stays_locked_while_the_drum_turns(home):
    assert ignored("문 열어 줘", running(home), 30) == LOCKED


def test_stopped_washer_does_not_go_on_until_the_door_is_closed(home):
    machine = paused(home)
    assert obey("문 열고 시작해", machine, 30) == f"문을 열었어요. {DOOR_OPEN}"
    assert machine.run.washer.state == "PAUSE"
    assert obey("문 닫고 시작해", machine, 30) == f"문을 닫았어요. {WENT_ON}"
    assert machine.run.playing


def test_feature_file_changed_after_install_is_not_run(home):
    put(home, "밤 탈수")
    spoil(home)
    machine = Machine(home)
    assert obey("밤 탈수 돌려 줘", machine) == CHANGED
    assert machine.run is None


def test_feature_file_that_is_gone_is_not_run(home):
    put(home, "밤 탈수")
    (home / "features").rename(home / "gone")
    machine = Machine(home)
    assert obey("밤 탈수 돌려 줘", machine) == "기능 파일이 없어 돌리지 않았습니다."
    assert machine.run is None
