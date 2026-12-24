"""켜 둔 기능을 함께 돌려 보기. 새 기능을 넣기 전에 이름이 같거나 하는 일이 같은 것을 찾아 고객이 정하게 한다."""

from pathlib import Path

import pytest

from core.package import save
from core.setup import install, read_setup, rollback
from core.together import SAME_NAME, SAME_WORK, clashes, ran
from maker.recorded import Recorded
from screen.home import Home

CODE = "def feature(washer):\n    washer.rinse(2)\n    washer.spin({rpm}, 5)\n"
NIGHT = "def feature(washer):\n    washer.rinse(2)\n    washer.spin(400 if washer.hour() >= 22 else {rpm}, 5)\n"


def scene(rpm: int, hour: int = 14, title: str = "낮") -> dict:
    steps = [{"do": "rinse", "times": 2}, {"do": "spin", "rpm": rpm, "minutes": 5}]
    return {"title": title, "start": {"hour": hour, "weekday": "수", "load_kg": 4, "events": []}, "expect": {"steps": steps}}


def package(tmp_path: Path, name: str, title: str, rpm: int = 800, code: str = CODE, scenes: list | None = None) -> Path:
    return save(tmp_path / "made", name, title, code.format(rpm=rpm), scenes or [scene(rpm)], "고객의 말")


def put(tmp_path: Path, home: Path, *args, **kwargs) -> None:
    install(home, package(tmp_path, *args, **kwargs), read_setup(home).number)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "washer"


def kinds(found: list) -> list[tuple[str, str]]:
    return [(clash.kind, clash.id) for clash in found]


def test_nothing_clashes_on_an_empty_washer(tmp_path, home):
    assert clashes(home, package(tmp_path, "soft-spin", "살살 탈수")) == []


def test_different_name_and_different_work_do_not_clash(tmp_path, home):
    put(tmp_path, home, "soft-spin", "살살 탈수", 800)
    assert clashes(home, package(tmp_path, "hard-spin", "센 탈수", 1000)) == []


def test_same_name_with_different_work_clashes(tmp_path, home):
    put(tmp_path, home, "soft-spin", "살살 탈수", 800)
    found = clashes(home, package(tmp_path, "softer-spin", "살살 탈수", 600))
    assert kinds(found) == [(SAME_NAME, "soft-spin")]
    assert found[0].text() == "이미 켜 둔 기능과 이름이 같은데 하는 일이 달라요. 둘 다 두면 '살살 탈수'라고 부를 때 먼저 넣은 쪽이 돌아요."


@pytest.mark.parametrize("title", ["살살탈수", " 살살  탈수! ", "살살, 탈수"])
def test_name_that_sounds_the_same_is_the_same_name(tmp_path, home, title):
    put(tmp_path, home, "soft-spin", "살살 탈수", 800)
    assert kinds(clashes(home, package(tmp_path, "softer-spin", title, 600))) == [(SAME_NAME, "soft-spin")]


def test_same_work_under_another_name_clashes(tmp_path, home):
    put(tmp_path, home, "soft-spin", "살살 탈수", 800)
    found = clashes(home, package(tmp_path, "gentle-spin", "부드러운 탈수", 800))
    assert kinds(found) == [(SAME_WORK, "soft-spin")]
    assert "'살살 탈수' 기능과 모든 장면에서 똑같이 움직여요" in found[0].text()


def test_work_is_compared_in_the_scenes_of_both_features(tmp_path, home):
    """낮에는 똑같이 돌지만 밤에는 다르다. 켜 둔 기능의 밤 장면까지 함께 돌려 봐야 다른 기능인 줄 안다."""
    put(tmp_path, home, "night-spin", "밤 탈수", 800, NIGHT, [scene(800), scene(400, 22, "밤")])
    assert clashes(home, package(tmp_path, "day-spin", "낮 탈수", 800)) == []
    assert ran(CODE.format(rpm=800), [scene(800)]) == ran(NIGHT.format(rpm=800), [scene(800)])  # 낮 장면만 보면 같다


def test_new_version_of_the_same_feature_does_not_clash_with_itself(tmp_path, home):
    put(tmp_path, home, "soft-spin", "살살 탈수", 800)
    assert clashes(home, package(tmp_path, "soft-spin", "살살 탈수", 600)) == []


def test_every_feature_that_is_on_is_run_and_reported_in_order(tmp_path, home):
    put(tmp_path, home, "soft-spin", "살살 탈수", 800)
    put(tmp_path, home, "hard-spin", "센 탈수", 1000)
    put(tmp_path, home, "strong-spin", "힘찬 탈수", 1000)
    assert kinds(clashes(home, package(tmp_path, "new-spin", "살살 탈수", 1000))) == [
        (SAME_NAME, "soft-spin"),
        (SAME_WORK, "hard-spin"),
        (SAME_WORK, "strong-spin"),
    ]


def test_feature_that_was_rolled_back_no_longer_clashes(tmp_path, home):
    put(tmp_path, home, "soft-spin", "살살 탈수", 800)
    rollback(home, read_setup(home).number)
    assert clashes(home, package(tmp_path, "softer-spin", "살살 탈수", 600)) == []


def test_feature_whose_files_were_changed_is_skipped_not_crashed(tmp_path, home):
    put(tmp_path, home, "soft-spin", "살살 탈수", 800)
    folder = next((home / "features" / "soft-spin").iterdir())
    (folder / "feature.py").write_text("def feature(washer):\n    washer.spin(1400, 5)\n", encoding="utf-8")
    assert clashes(home, package(tmp_path, "gentle-spin", "부드러운 탈수", 800)) == []


def test_package_that_cannot_be_read_gives_no_clash(tmp_path, home):
    put(tmp_path, home, "soft-spin", "살살 탈수", 800)
    assert clashes(home, tmp_path / "nowhere") == []
    broken = package(tmp_path, "gentle-spin", "부드러운 탈수", 800)
    (broken / "scenes.json").write_text("[{", encoding="utf-8")
    assert clashes(home, broken) == []


def offered(tmp_path: Path, text: str) -> Home:
    home = Home(tmp_path, Recorded())
    home.say(text)
    for _ in range(4):
        if home.offer or not home.talk:
            break
        home.say(home.view()["phone"]["chips"][0])
    assert home.offer, home.messages[-1]
    return home


def test_phone_tells_the_customer_before_installing_and_lets_them_decide(tmp_path):
    """같은 부탁을 다른 이름의 기능으로 미리 넣어 둔 집. 새 제안에는 부딪힌다는 말이 붙고, 넣을지는 그대로 고객이 정한다."""
    first = offered(tmp_path, "밤에는 살살 탈수해 줘.")
    folder = first.offer.folder
    twin = save(tmp_path / "twin", "twin-spin", "쌍둥이 기능", (folder / "feature.py").read_text(encoding="utf-8"), [], "고객의 말")
    (twin / "scenes.json").write_bytes((folder / "scenes.json").read_bytes())
    install(tmp_path / "washer", twin, 0)
    home = offered(tmp_path, "밤에는 살살 탈수해 줘.")
    said = [message["text"] for message in home.messages if message["who"] == "ai"]
    assert said[-2] == "새 기능을 만들었어요. 세탁기에 넣기 전에 어떻게 도는지 봐 주세요."
    assert said[-1] == "이미 켜 둔 '쌍둥이 기능' 기능과 모든 장면에서 똑같이 움직여요. 같은 기능을 하나 더 넣게 돼요. 그래도 넣을지 정해 주세요."
    assert home.offer and home.approve(home.view()["phone"]["seen"]).startswith("세탁기에 넣었어요.")  # 넣겠다고 하면 들어간다


def test_phone_says_nothing_extra_when_nothing_clashes(tmp_path):
    home = offered(tmp_path, "밤에는 살살 탈수해 줘.")
    assert [message["text"] for message in home.messages if message["who"] == "ai"][-1].startswith("새 기능을 만들었어요.")
