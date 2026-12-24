"""설치와 되돌리기 시험. 검사와 시험을 통과한 꾸러미만 들어가고, 거절하면 세탁기는 한 글자도 달라지지 않아야 한다."""

import contextlib
import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

import pytest

from core import checker
from core.package import MAX_MADE_FROM, MAX_TITLE, save
from core.setup import FILES, Refused, Setup, install, open_feature, read_past, read_setup, rollback
from core.washer import Scene, Washer

CODE = "def feature(washer):\n    washer.rinse(2)\n    washer.spin({rpm}, 5)\n"


def scene(rpm: int = 800, title: str = "낮") -> dict:
    steps = [{"do": "rinse", "times": 2}, {"do": "spin", "rpm": rpm, "minutes": 5}]
    return {"title": title, "start": {"hour": 14, "weekday": "수", "load_kg": 4, "events": []}, "expect": {"steps": steps}}


def package(tmp_path: Path, name: str = "soft-spin", title: str = "살살 탈수", rpm: int = 800) -> Path:
    return save(tmp_path / "made", name, title, CODE.format(rpm=rpm), [scene(rpm)], "고객의 말")


def put(pkg: Path, file: str, text: str | bytes) -> Path:
    """저장한 뒤에 꾸러미의 파일 하나를 바꿔 쓴다. 꾸러미 폴더는 누구나 손댈 수 있는 자료다."""
    (pkg / file).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return pkg


def rewrite(pkg: Path, drop: str = "", **fields) -> Path:
    """feature.json의 칸을 고치거나(fields) 지운다(drop)."""
    card = {**json.loads((pkg / "feature.json").read_text(encoding="utf-8")), **fields}
    card.pop(drop, None)
    return put(pkg, "feature.json", json.dumps(card))


def retouch(home: Path, name: str, **fields) -> None:
    """setup.json에 적힌 기능 하나의 칸을 고쳐 쓴다. 예전 규칙으로 넣었거나 누가 손댄 기록을 흉내 낸다."""
    path = home / "setup.json"
    cards = json.loads(path.read_text(encoding="utf-8"))
    for card in cards:
        card["features"] = [{**feature, **fields} if feature["id"] == name else feature for feature in card["features"]]
    path.write_text(json.dumps(cards, ensure_ascii=False), encoding="utf-8")


def retag(home: Path, name: str = "soft-spin") -> None:
    """넣어 둔 파일을 고친 뒤 기록의 지문과 폴더 이름까지 맞춰 둔다. 서명이 없어 지문만으로는 이런 손질을 알 수 없다."""
    folder = next(home.rglob("feature.py")).parent
    whole = hashlib.sha256()
    for file in FILES:
        whole.update(hashlib.sha256((folder / file).read_bytes()).digest())
    retouch(home, name, digest=whole.hexdigest())
    folder.rename(folder.with_name(f"v1-{whole.hexdigest()[:8]}"))


def chain(tmp_path: Path, home: Path, *names: str) -> Setup:
    """이름마다 기능을 하나씩 차례로 넣고 마지막 묶음을 돌려준다."""
    setup = read_setup(home)
    for name in names:
        setup = install(home, package(tmp_path, name, f"기능 {name}"), seen=setup.number)
    return setup


def ids(setup: Setup) -> list[str]:
    return [feature.id for feature in setup.features]


def spins(home: Path, name: str = "soft-spin") -> list[str]:
    washer = Washer(Scene()).run(open_feature(home, name))
    return [step.detail for step in washer.steps if step.state == "SPINNING"]


def everything(folder: Path) -> dict[str, bytes | None]:
    """폴더 안의 모든 파일과 그 내용. 폴더는 None으로 적는다."""
    return {path.relative_to(folder).as_posix(): path.read_bytes() if path.is_file() else None for path in folder.rglob("*")}


def strays(tmp_path: Path) -> list[str]:
    """꾸러미 폴더(made)와 세탁기의 setup.json, features 밖에 생긴 것."""
    paths = [path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*")]
    return [path for path in paths if not re.match(r"made(/|$)|washer$|washer/setup\.json$|washer/features(/|$)", path)]


@contextlib.contextmanager
def unchanged(home: Path):
    """안에서 무슨 일이 나도 세탁기 폴더가 그대로인지 본다."""
    before = everything(home)
    try:
        yield
    finally:
        assert everything(home) == before


def power_cut(*_):
    raise OSError("전원이 꺼짐")


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "washer"


# 처음과 설치


def test_new_washer_is_empty_and_reading_creates_nothing(home):
    setup = read_setup(home)
    assert (setup.number, setup.features, setup.before, setup.why) == (0, (), None, "처음")
    assert [old.number for old in setup.history] == [0] and not home.exists()


def test_install_adds_the_feature(tmp_path, home):
    setup = install(home, package(tmp_path), seen=0)
    (feature,) = setup.features
    assert (setup.number, setup.before, setup.why) == (1, 0, "설치: 살살 탈수")
    assert (feature.id, feature.version, feature.title, feature.made_from) == ("soft-spin", 1, "살살 탈수", "고객의 말")
    assert setup.get("soft-spin") is feature and setup.get("quick-rinse") is None


def test_install_returns_what_it_wrote(tmp_path, home):
    assert install(home, package(tmp_path), seen=0) == read_setup(home)


def test_installed_feature_does_the_work_of_the_package(tmp_path, home):
    install(home, package(tmp_path, rpm=600), seen=0)
    assert spins(home) == ["탈수 600"]


def test_package_is_copied_whole_into_its_own_folder(tmp_path, home):
    pkg = package(tmp_path)
    (feature,) = install(home, pkg, seen=0).features
    folder = home / "features" / "soft-spin" / f"v1-{feature.digest[:8]}"
    assert everything(folder) == everything(pkg) and set(everything(folder)) == set(FILES)


def test_only_the_three_package_files_are_copied(tmp_path, home):
    pkg = put(package(tmp_path), "몰래.py", "import os")
    install(home, pkg, seen=0)
    assert not list(home.rglob("몰래.py"))


def test_install_writes_only_inside_the_washer_and_leaves_the_package_alone(tmp_path, home):
    pkg = package(tmp_path)
    before = everything(pkg)
    install(home, pkg, seen=0)
    assert strays(tmp_path) == [] and everything(pkg) == before


def test_washer_keeps_its_own_copy_when_the_package_changes_later(tmp_path, home):
    pkg = package(tmp_path)
    install(home, pkg, seen=0)
    put(pkg, "feature.py", CODE.format(rpm=1400))
    assert spins(home) == ["탈수 800"]


def test_features_sit_side_by_side_in_the_order_installed(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    setup = install(home, package(tmp_path, "quick-rinse", "빠른 헹굼"), seen=1)
    assert (ids(setup), setup.before, setup.why) == (["soft-spin", "quick-rinse"], 1, "설치: 빠른 헹굼")


def test_same_id_again_replaces_the_old_version(tmp_path, home):
    install(home, package(tmp_path, rpm=800), seen=0)
    setup = install(home, package(tmp_path, rpm=1000), seen=1)
    assert [(feature.id, feature.version) for feature in setup.features] == [("soft-spin", 2)]
    assert setup.why == "고침: 살살 탈수" and spins(home) == ["탈수 1000"]


def test_very_same_package_again_still_counts_as_a_change(tmp_path, home):
    pkg = package(tmp_path)
    first = install(home, pkg, seen=0)
    again = install(home, pkg, seen=1)
    assert (again.number, again.features, again.why) == (2, first.features, "고침: 살살 탈수")


def test_installing_again_repairs_files_changed_inside_the_washer(tmp_path, home):
    pkg = package(tmp_path)
    install(home, pkg, seen=0)
    next(home.rglob("feature.py")).write_text(CODE.format(rpm=1400), encoding="utf-8")
    install(home, pkg, seen=1)
    assert spins(home) == ["탈수 800"]


def test_installing_from_the_washers_own_copy_is_safe(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    own = next(home.rglob("feature.py")).parent
    assert install(home, own, seen=1).why == "고침: 살살 탈수" and spins(home) == ["탈수 800"]


def test_two_washers_share_nothing(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    other = install(tmp_path / "옆집", package(tmp_path, "quick-rinse", "빠른 헹굼"), seen=0)
    assert (ids(read_setup(home)), ids(other), other.number) == (["soft-spin"], ["quick-rinse"], 1)


# 승낙한 번호


@pytest.mark.parametrize("seen", [1, -1, 99, None, "0"])
def test_wrong_number_on_a_new_washer_is_refused_and_creates_nothing(tmp_path, home, seen):
    with pytest.raises(Refused, match="바뀌었습니다"):
        install(home, package(tmp_path), seen=seen)
    assert not home.exists()


def test_install_with_a_number_seen_before_another_change_is_refused(tmp_path, home):
    first = install(home, package(tmp_path), seen=0)
    with unchanged(home), pytest.raises(Refused, match="바뀌었습니다"):
        install(home, package(tmp_path, "quick-rinse", "빠른 헹굼"), seen=0)
    assert read_setup(home) == first


@pytest.mark.parametrize("seen", [0, 2, -1])
def test_rollback_with_a_wrong_number_is_refused(tmp_path, home, seen):
    install(home, package(tmp_path), seen=0)
    with unchanged(home), pytest.raises(Refused, match="바뀌었습니다"):
        rollback(home, seen)


def test_refusal_does_not_use_up_the_number(tmp_path, home):
    with pytest.raises(Refused):
        install(home, put(package(tmp_path, "quick-rinse", "빠른 헹굼"), "scenes.json", "[]"), seen=0)
    assert install(home, package(tmp_path), seen=0).number == 1


def test_only_one_of_many_installs_at_once_gets_in(tmp_path, home):
    packages = [package(tmp_path, f"feature-{n}", f"기능 {n}") for n in range(8)]
    gate, results = threading.Barrier(len(packages)), []

    def press(pkg):
        gate.wait()
        try:
            results.append(str(install(home, pkg, seen=0).number))
        except Refused:
            results.append("거절")

    threads = [threading.Thread(target=press, args=(pkg,)) for pkg in packages]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["1", *["거절"] * 7] and len(read_setup(home).features) == 1


# 넣기 전에 다시 하는 검사와 시험


@pytest.mark.parametrize(
    "file, text",
    [
        ("feature.py", "import os\n" + CODE.format(rpm=800)),
        ("feature.py", "def feature(washer):\n    washer.unlock_door()\n"),
        ("feature.py", CODE.format(rpm=1400)),  # 검사는 통과하지만 장면과 다른 일을 한다
        ("feature.py", CODE.format(rpm=800) + "    washer.spin(800 * 2, 5)\n"),  # 돌려 봐야 한계를 넘는 줄 안다
        ("feature.py", CODE.format(rpm=800) + "    half = 1 / 0\n"),
        ("feature.py", "def feature(washer:\n"),
        ("feature.py", ""),
        ("feature.py", b"\xff\xfe"),
        ("scenes.json", "[]"),
        ("scenes.json", "[{"),
        ("scenes.json", json.dumps([{"title": "낮"}])),
        ("scenes.json", json.dumps([{**scene(), "expect": {}}])),
        ("scenes.json", json.dumps([{**scene(), "start": {"hour": 25}}])),
        ("scenes.json", json.dumps([scene(), scene(rpm=1400, title="밤")])),
        ("feature.json", ""),
        ("feature.json", "{"),
        ("feature.json", "{}"),
    ],
)
def test_package_changed_after_saving_is_refused_and_the_washer_stays_as_it_was(tmp_path, home, file, text):
    install(home, package(tmp_path), seen=0)
    pkg = put(package(tmp_path, "quick-rinse", "빠른 헹굼"), file, text)
    with unchanged(home), pytest.raises(Refused):
        install(home, pkg, seen=1)


def test_refusal_names_the_scene_that_failed(tmp_path, home):
    pkg = put(package(tmp_path), "scenes.json", json.dumps([scene(), scene(rpm=1400, title="한밤")]))
    with pytest.raises(Refused, match="시험을 통과하지 못해 설치하지 않았습니다: 한밤$"):
        install(home, pkg, seen=0)


def test_package_without_scenes_is_refused(tmp_path, home):
    with pytest.raises(Refused, match="시험할 장면이 없음"):
        install(home, put(package(tmp_path), "scenes.json", "[]"), seen=0)
    assert not home.exists()


@pytest.mark.parametrize("file", FILES)
def test_package_with_a_missing_file_is_refused(tmp_path, home, file):
    pkg = package(tmp_path)
    (pkg / file).unlink()
    with pytest.raises(Refused, match="설치할 수 없는 꾸러미"):
        install(home, pkg, seen=0)
    assert not home.exists()


def test_package_folder_that_does_not_exist_is_refused(tmp_path, home):
    with pytest.raises(Refused, match="설치할 수 없는 꾸러미"):
        install(home, tmp_path / "없는-꾸러미", seen=0)
    assert not home.exists()


# 되돌리기


def test_rollback_undoes_the_last_install(tmp_path, home):
    chain(tmp_path, home, "a", "b")
    setup = rollback(home, seen=2)
    assert (setup.number, ids(setup), setup.before, setup.why) == (3, ["a"], 0, "되돌림: 설치: 기능 b")
    assert setup == read_setup(home)


def test_rollback_on_an_empty_washer_is_refused(home):
    with pytest.raises(Refused, match="되돌릴 것이 없습니다"):
        rollback(home, seen=0)
    assert not home.exists()


def test_rollback_repeats_back_to_the_empty_washer_and_then_stops(tmp_path, home):
    setup, left = chain(tmp_path, home, "a", "b", "c"), []
    for _ in range(3):
        setup = rollback(home, setup.number)
        left.append(ids(setup))
    assert left == [["a", "b"], ["a"], []] and (setup.number, setup.before) == (6, None)
    with unchanged(home), pytest.raises(Refused, match="되돌릴 것이 없습니다"):
        rollback(home, seen=6)


def test_before_is_the_number_rollback_returns_to(tmp_path, home):
    setup = chain(tmp_path, home, "a", "b", "c")
    while setup.before is not None:
        want = setup.history[setup.before].features
        setup = rollback(home, setup.number)
        assert setup.features == want


def test_rollback_brings_back_the_replaced_version(tmp_path, home):
    first = install(home, package(tmp_path, rpm=800), seen=0)
    install(home, package(tmp_path, rpm=1000), seen=1)
    assert rollback(home, seen=2).features == first.features and spins(home) == ["탈수 800"]


def test_rolled_back_install_does_not_come_back(tmp_path, home):
    chain(tmp_path, home, "a")
    rollback(home, seen=1)
    chain(tmp_path, home, "b")
    assert ids(rollback(home, seen=3)) == []
    with pytest.raises(Refused, match="되돌릴 것이 없습니다"):
        rollback(home, seen=4)


def test_rollback_after_a_new_install_follows_the_new_path(tmp_path, home):
    chain(tmp_path, home, "a", "b")
    rollback(home, seen=2)
    assert ids(chain(tmp_path, home, "c")) == ["a", "c"]
    assert [ids(rollback(home, seen)) for seen in (4, 5)] == [["a"], []]


def test_every_change_adds_one_numbered_entry(tmp_path, home):
    chain(tmp_path, home, "a", "b")
    rollback(home, seen=2)
    setup = chain(tmp_path, home, "c")
    cards = json.loads((home / "setup.json").read_text(encoding="utf-8"))
    assert [card["number"] for card in cards] == [old.number for old in setup.history] == [0, 1, 2, 3, 4]
    assert [card["before"] for card in cards] == [None, 0, 1, 0, 3]
    assert [card["why"] for card in cards] == ["처음", "설치: 기능 a", "설치: 기능 b", "되돌림: 설치: 기능 b", "설치: 기능 c"]


def test_whatever_is_in_the_washer_can_be_opened_after_any_mix_of_changes(tmp_path, home):
    old, new = package(tmp_path, rpm=800), package(tmp_path, rpm=1000)
    other = package(tmp_path, "quick-rinse", "빠른 헹굼", rpm=600)
    rpm = {("soft-spin", 1): 800, ("soft-spin", 2): 1000, ("quick-rinse", 1): 600}
    for change in (old, other, new, None, None, new, old, None, None, None):  # None은 되돌리기
        seen = read_setup(home).number
        setup = rollback(home, seen) if change is None else install(home, change, seen)
        assert all(spins(home, feature.id) == [f"탈수 {rpm[feature.id, feature.version]}"] for feature in setup.features)
    assert (setup.number, setup.features) == (10, ())


# 기능 꺼내기


def test_feature_that_is_not_in_the_washer_is_refused(tmp_path, home):
    with pytest.raises(Refused, match="세탁기에 없는 기능"):
        open_feature(home, "soft-spin")
    install(home, package(tmp_path), seen=0)
    with pytest.raises(Refused, match="세탁기에 없는 기능"):
        open_feature(home, "quick-rinse")


def test_rolled_back_feature_cannot_be_opened(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    rollback(home, seen=1)
    with pytest.raises(Refused, match="세탁기에 없는 기능"):
        open_feature(home, "soft-spin")


@pytest.mark.parametrize("file", FILES)
def test_file_changed_after_install_is_refused_until_it_is_put_back(tmp_path, home, file):
    install(home, package(tmp_path), seen=0)
    path = next(home.rglob(file))
    original = path.read_bytes()
    path.write_bytes(original + b" ")
    with pytest.raises(Refused, match="기능 파일이 바뀌어"):
        open_feature(home, "soft-spin")
    path.write_bytes(original)
    assert spins(home) == ["탈수 800"]


def test_swapped_code_is_refused_even_when_the_checker_would_pass_it(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    next(home.rglob("feature.py")).write_text(CODE.format(rpm=1400), encoding="utf-8")
    with pytest.raises(Refused, match="기능 파일이 바뀌어"):
        open_feature(home, "soft-spin")


@pytest.mark.parametrize("file", FILES)
def test_missing_installed_file_is_refused(tmp_path, home, file):
    install(home, package(tmp_path), seen=0)
    next(home.rglob(file)).unlink()
    with pytest.raises(Refused, match="기능 파일이 없어"):
        open_feature(home, "soft-spin")


def test_old_version_changed_behind_the_back_is_caught_after_rollback(tmp_path, home):
    install(home, package(tmp_path, rpm=800), seen=0)
    old = next(home.rglob("feature.py"))
    install(home, package(tmp_path, rpm=1000), seen=1)
    old.write_text(CODE.format(rpm=1400), encoding="utf-8")
    assert spins(home) == ["탈수 1000"]
    rollback(home, seen=2)
    with pytest.raises(Refused, match="기능 파일이 바뀌어"):
        open_feature(home, "soft-spin")


def test_reading_and_opening_change_nothing(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    with unchanged(home):
        read_setup(home)
        open_feature(home, "soft-spin")


# setup.json


def test_setup_file_holds_the_whole_history_in_readable_korean(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    text = (home / "setup.json").read_text(encoding="utf-8")
    assert "설치: 살살 탈수" in text
    assert [set(card) for card in json.loads(text)] == [{"number", "features", "before", "why"}] * 2


def test_no_draft_is_left_after_a_change(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    rollback(home, seen=1)
    assert sorted(path.name for path in home.iterdir()) == ["features", "setup.json"]


def test_leftover_draft_from_a_power_cut_is_ignored_and_then_cleared(tmp_path, home):
    home.mkdir()
    (home / "setup.json.new").write_text('[{"number": 7, 반쯤 적힌', encoding="utf-8")
    assert read_setup(home).number == 0
    assert install(home, package(tmp_path), seen=0) == read_setup(home)
    assert not (home / "setup.json.new").exists()


def test_power_cut_before_the_swap_keeps_the_old_setup(tmp_path, home, monkeypatch):
    first = install(home, package(tmp_path), seen=0)
    monkeypatch.setattr(os, "replace", power_cut)
    with pytest.raises(OSError, match="전원이 꺼짐"):
        rollback(home, seen=1)
    monkeypatch.undo()
    assert read_setup(home) == first and spins(home) == ["탈수 800"]
    assert rollback(home, seen=1).number == 2


@pytest.mark.parametrize("text", ["", "[]", "{}", "null", "[{}]", "[1]", '[{"number": 1, "features": ['])
def test_broken_setup_file_stops_every_change_and_is_never_overwritten(tmp_path, home, text):
    install(home, package(tmp_path), seen=0)
    (home / "setup.json").write_text(text, encoding="utf-8")
    other = package(tmp_path, "quick-rinse", "빠른 헹굼")
    for change in (lambda: install(home, other, seen=0), lambda: rollback(home, seen=0)):
        with unchanged(home), pytest.raises(Refused, match="기록을 읽을 수 없습니다"):
            change()


@pytest.mark.parametrize("text", ["", "[]", "null", '[{"number": 1, "features": ['])
def test_broken_setup_file_is_refused_not_crashed(tmp_path, home, text):
    pkg = package(tmp_path)
    install(home, pkg, seen=0)
    (home / "setup.json").write_text(text, encoding="utf-8")
    for use in (lambda: rollback(home, seen=1), lambda: open_feature(home, "soft-spin"), lambda: install(home, pkg, seen=1)):
        with pytest.raises(Refused):
            use()


@pytest.mark.parametrize(
    "old, new",
    [
        ('"number": 1', '"number": 5'),  # 번호는 0부터 차례로 는다
        ('"before": 0', '"before": 1'),  # 되돌아갈 번호는 제 번호보다 앞이다
        ('"why": "설치: 살살 탈수"', '"why": 5'),
        ('"why": "설치: 살살 탈수"', '"why": "설치: \\ud800"'),  # 반쪽 글자. 읽히면 다음에 기록을 쓰다가 죽는다
        ('"why": "설치: 살살 탈수"', '"why": "설치: 살살 탈수", "note": "메모"'),
        ('"why": "설치: 살살 탈수"', '"why": "설치: 살살 탈수", "history": []'),  # Setup의 칸 이름이지만 파일에 적는 칸이 아니다
        ('"why": "설치: 살살 탈수"', '"reason": "설치: 살살 탈수"'),
        ('"version": 1', '"version": "1"'),
        ('"id": "soft-spin"', '"id": 5'),
        ('"id": "soft-spin"', '"id": "\\udfff"'),
    ],
)
def test_setup_file_with_a_value_that_cannot_be_right_is_refused(tmp_path, home, old, new):
    install(home, package(tmp_path), seen=0)
    text = (home / "setup.json").read_text(encoding="utf-8")
    assert old in text
    (home / "setup.json").write_text(text.replace(old, new), encoding="utf-8")
    for use in (lambda: read_setup(home), lambda: rollback(home, seen=1), lambda: open_feature(home, "soft-spin")):
        with unchanged(home), pytest.raises(Refused, match="기록을 읽을 수 없습니다"):
            use()


def test_setup_file_saved_again_by_notepad_is_still_read(tmp_path, home):
    first = install(home, package(tmp_path), seen=0)
    path = home / "setup.json"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes().replace(b"\n", b"\r\n"))  # 메모장은 맨 앞에 표시를 붙이고 줄 끝을 바꾼다
    assert read_setup(home) == first and spins(home) == ["탈수 800"]
    assert rollback(home, seen=1).number == 2


# 읽는 중인 setup.json. Windows에서는 누가 읽는 동안 바꿔 끼우지 못하고, 바꿔 끼우는 동안 읽지 못한다


def test_change_goes_through_while_someone_is_reading_the_setup_file(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    reader = open(home / "setup.json", encoding="utf-8")
    closing = threading.Timer(0.05, reader.close)  # 화면이 읽는 것은 잠깐이다
    closing.start()
    assert rollback(home, seen=1).number == 2
    closing.join()


def test_swap_is_tried_again_when_the_setup_file_is_busy_for_a_moment(tmp_path, home, monkeypatch):
    install(home, package(tmp_path), seen=0)
    swap, tries = os.replace, []

    def busy_twice(*paths):
        tries.append(paths)
        if len(tries) < 3:
            raise PermissionError("누가 읽는 중")
        swap(*paths)

    monkeypatch.setattr(os, "replace", busy_twice)
    assert rollback(home, seen=1).number == 2 and len(tries) == 3
    monkeypatch.undo()
    assert read_setup(home).number == 2 and not (home / "setup.json.new").exists()


def test_swap_that_stays_blocked_gives_up_within_a_second_and_keeps_the_old_setup(tmp_path, home, monkeypatch):
    first = install(home, package(tmp_path), seen=0)

    def blocked(*_):
        raise PermissionError("누가 계속 읽는 중")

    monkeypatch.setattr(os, "replace", blocked)
    began = time.monotonic()
    with pytest.raises(PermissionError, match="계속 읽는 중"):
        rollback(home, seen=1)
    assert time.monotonic() - began < 1
    monkeypatch.undo()
    assert read_setup(home) == first and spins(home) == ["탈수 800"]
    assert rollback(home, seen=1).number == 2


def test_reading_is_tried_again_when_the_setup_file_is_being_swapped(tmp_path, home, monkeypatch):
    first = install(home, package(tmp_path), seen=0)
    read, tries = Path.read_bytes, []

    def busy_once(path):
        tries.append(path)
        if len(tries) < 2:
            raise PermissionError("바꿔 끼우는 중")
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", busy_once)
    assert read_setup(home) == first and len(tries) == 2


def test_setup_file_that_stays_unreadable_is_refused(tmp_path, home, monkeypatch):
    install(home, package(tmp_path), seen=0)

    def locked(path):
        raise PermissionError("다른 프로그램이 잡고 있음")

    monkeypatch.setattr(Path, "read_bytes", locked)
    with pytest.raises(Refused, match="기록을 읽을 수 없습니다"):
        read_setup(home)


def test_many_readers_at_once_do_not_stop_a_change(tmp_path, home):
    pkg = package(tmp_path)
    stop, failed = threading.Event(), []

    def keep_reading():
        while not stop.is_set():
            try:
                read_setup(home)
            except Exception as error:  # 읽다가 난 것은 무엇이든 실패로 센다
                failed.append(error)

    readers = [threading.Thread(target=keep_reading) for _ in range(4)]
    for reader in readers:
        reader.start()
    try:
        for number in range(20):
            install(home, pkg, number) if number % 2 == 0 else rollback(home, number)
    finally:
        stop.set()
        for reader in readers:
            reader.join()
    assert failed == [] and read_setup(home).number == 20


# 꾸러미에 적힌 이름과 값. 꾸러미는 누구나 손댈 수 있는 자료라 적힌 대로 믿지 않는다


@pytest.mark.parametrize(
    "field, value",
    [
        ("featureId", "../../escaped"),
        ("featureId", "../escaped"),
        ("featureId", "{tmp}/elsewhere"),
        ("featureId", "../setup.json.new"),
        ("version", "/../../../../up"),
    ],
)
def test_names_in_the_card_cannot_point_outside_the_features_folder(tmp_path, home, field, value):
    pkg = rewrite(package(tmp_path), **{field: value.format(tmp=tmp_path.as_posix())})
    with pytest.raises(Refused, match="설치할 수 없는 꾸러미"):
        install(home, pkg, seen=0)
    assert strays(tmp_path) == [] and not home.exists()


@pytest.mark.parametrize(
    "field, value",
    [
        ("featureId", "nul"),  # Windows가 폴더 이름으로 받지 않는다
        ("featureId", "a" * 300),
        ("featureId", "SOFT-SPIN"),  # Windows에서는 soft-spin과 같은 폴더가 된다
        ("featureId", "soft spin"),
        ("featureId", ""),
        ("version", 0),
        ("version", -1),
        ("version", True),
        ("version", 10**300),  # 폴더 이름이 300자가 넘는다
    ],
)
def test_name_that_cannot_be_a_folder_name_is_refused_and_creates_nothing(tmp_path, home, field, value):
    with pytest.raises(Refused, match="설치할 수 없는 꾸러미"):
        install(home, rewrite(package(tmp_path), **{field: value}), seen=0)
    assert not home.exists()


@pytest.mark.parametrize("name", ["../setup.json", "../setup.json.new"])
def test_one_bad_package_cannot_lock_the_washer_for_good(tmp_path, home, name):
    with pytest.raises(Refused):
        install(home, rewrite(package(tmp_path, "evil", "나쁜 꾸러미"), featureId=name), seen=0)
    assert install(home, package(tmp_path), seen=read_setup(home).number).features


@pytest.mark.parametrize("field", ["featureId", "version", "title", "madeFrom", "appliances"])
def test_card_with_a_missing_field_is_refused(tmp_path, home, field):
    with pytest.raises(Refused):
        install(home, rewrite(package(tmp_path), drop=field), seen=0)
    assert not home.exists()


@pytest.mark.parametrize("appliances", [["dryer"], ["washer", "dryer"], [], None, 5, "washer"])
def test_card_for_other_appliances_is_refused(tmp_path, home, appliances):
    with pytest.raises(Refused):
        install(home, rewrite(package(tmp_path), appliances=appliances), seen=0)
    assert not home.exists()


@pytest.mark.parametrize(
    "file, text",
    [
        ("feature.json", "[]"),
        ("feature.json", "null"),
        ("feature.json", '"feature"'),
        ("feature.json", "[" * 100_000),  # 읽다가 파이썬이 포기할 만큼 깊다
        ("scenes.json", "null"),
        ("scenes.json", "[1]"),
        ("scenes.json", "[" * 100_000),
        ("scenes.json", json.dumps({"낮": scene()})),
        ("scenes.json", json.dumps([{**scene(), "start": {"hour": "열시"}}])),
        ("scenes.json", json.dumps([{**scene(), "start": {"temp": 40}}])),
        ("scenes.json", json.dumps([{**scene(), "expect": ["steps"]}])),
        ("scenes.json", json.dumps([{**scene(rpm=1400), "title": 5}])),  # 통과하지 못한 장면의 제목이 글자가 아님
    ],
)
def test_wrongly_shaped_package_is_refused(tmp_path, home, file, text):
    with pytest.raises(Refused):
        install(home, put(package(tmp_path), file, text), seen=0)
    assert not home.exists()


@pytest.mark.parametrize(
    "field, value",
    [
        ("featureId", 5),
        ("version", "1"),
        ("version", None),
        ("version", 1.5),
        ("title", None),
        ("title", 123),
        ("title", ["가"]),
        ("title", "\ud800"),  # UTF-8로 적을 수 없는 반쪽 글자
        ("madeFrom", 123),
        ("madeFrom", "\ud800"),
    ],
)
def test_card_with_a_value_of_the_wrong_kind_is_refused(tmp_path, home, field, value):
    with pytest.raises(Refused):
        install(home, rewrite(package(tmp_path), **{field: value}), seen=0)
    assert not home.exists()


def test_refusal_of_a_broken_package_is_a_plain_sentence(tmp_path, home):
    said = "설치할 수 없는 꾸러미입니다: 기능 파일이 없거나 잘못 적혀 있습니다. 원하는 기능을 다시 말해 주세요."
    for pkg in (put(package(tmp_path), "scenes.json", "[{"), put(package(tmp_path), "feature.json", "[]"), tmp_path / "없는-꾸러미"):
        with pytest.raises(Refused) as refusal:
            install(home, pkg, seen=0)
        assert str(refusal.value) == said


@pytest.mark.parametrize(
    "fields, drop, where",
    [
        ({}, "title", "제목"),
        ({"title": 5}, "", "제목"),
        ({}, "madeFrom", "고객의 말"),
        ({}, "appliances", "가전"),
        ({"appliances": ["dryer"]}, "", "가전"),
        ({}, "featureId", "이름이나 버전"),
        ({"version": "1"}, "", "이름이나 버전"),
    ],
)
def test_refusal_names_the_field_of_the_card_that_is_missing_or_wrong(tmp_path, home, fields, drop, where):
    with pytest.raises(Refused) as refusal:
        install(home, rewrite(package(tmp_path), drop, **fields), seen=0)
    assert str(refusal.value) == f"설치할 수 없는 꾸러미입니다: 기능 소개의 {where}이 없거나 잘못 적혀 있습니다. 원하는 기능을 다시 말해 주세요."


@pytest.mark.parametrize(
    "wrong, why",
    [
        ({"expect": {}}, "밤: 기대하는 것이 없음"),
        ({"extra": 1}, "밤: 모르는 칸 ['extra']"),
        ({"expect": {"steps": [{"do": "dance"}]}}, "밤: 잘못 적은 일 {'do': 'dance'}"),
        ({"expect": {"steps": [{"do": "rinse", "times": [3, 2]}]}}, "밤: 앞뒤가 바뀐 값 {'do': 'rinse', 'times': [3, 2]}"),
        ({"expect": {"notices": ["7시"]}}, "시각은 07:00이나 ['07:00', '07:05']처럼 적어야 함: 7시"),
        ({"expect": {"steps": [{"do": "rinse", "times": "2"}]}}, "제목이 글이 아니거나 수가 올 자리에 다른 것이 있음"),
    ],
)
def test_refusal_names_the_scene_and_what_is_wrong_in_it(tmp_path, home, wrong, why):
    pkg = put(package(tmp_path), "scenes.json", json.dumps([scene(), {**scene(title="밤"), **wrong}]))
    with pytest.raises(Refused) as refusal:
        install(home, pkg, seen=0)
    assert str(refusal.value) == f"설치할 수 없는 꾸러미입니다: 2번째 장면이 잘못 적혀 있습니다({why}). 원하는 기능을 다시 말해 주세요."


@pytest.mark.parametrize(
    "wrong",
    [
        5,  # 장면이 아님. 파이썬이 낸 영어 오류는 고객에게 보이지 않는다
        {**scene(), "start": {"events": [[1]]}},
        {**scene(title="\ud800"), "expect": {}},  # 적을 수 없는 글자가 든 까닭
        {**scene(), "가" * 300: 1},  # 끝없이 긴 까닭
    ],
)
def test_refusal_leaves_out_a_reason_the_customer_cannot_read(tmp_path, home, wrong):
    pkg = put(package(tmp_path), "scenes.json", json.dumps([scene(), wrong]))
    with pytest.raises(Refused) as refusal:
        install(home, pkg, seen=0)
    assert str(refusal.value) == "설치할 수 없는 꾸러미입니다: 2번째 장면이 잘못 적혀 있습니다. 원하는 기능을 다시 말해 주세요."
    assert refusal.value.__cause__.__cause__ is not None  # 자세한 까닭은 고치는 사람이 볼 수 있게 이어 둔다


def test_refusal_of_code_the_checker_rejects_says_what_is_wrong(tmp_path, home):
    pkg = put(package(tmp_path), "feature.py", "def feature(washer):\n    washer.unlock_door()\n")
    with pytest.raises(Refused, match="설치할 수 없는 꾸러미입니다: .*허용하지 않은 동작: unlock_door"):
        install(home, pkg, seen=0)


# 같은 꾸러미를 다시 넣기


def test_power_cut_while_installing_the_same_package_again_keeps_the_feature_usable(tmp_path, home, monkeypatch):
    pkg = package(tmp_path)
    install(home, pkg, seen=0)
    monkeypatch.setattr(Path, "write_bytes", power_cut)
    with contextlib.suppress(OSError):
        install(home, pkg, seen=1)
    monkeypatch.undo()
    assert spins(home) == ["탈수 800"]


def test_same_package_again_goes_in_while_its_installed_file_is_open(tmp_path, home):
    pkg = package(tmp_path)
    install(home, pkg, seen=0)
    with open(next(home.rglob("scenes.json")), "rb"):  # Windows에서는 열려 있는 파일을 지우지 못한다
        assert install(home, pkg, seen=1).number == 2
    assert spins(home) == ["탈수 800"]


def test_power_cut_while_repairing_changed_files_keeps_the_setup_and_the_next_try_repairs(tmp_path, home, monkeypatch):
    pkg = package(tmp_path)
    first = install(home, pkg, seen=0)
    next(home.rglob("feature.py")).write_text(CODE.format(rpm=1400), encoding="utf-8")
    monkeypatch.setattr(Path, "write_bytes", power_cut)
    with pytest.raises(OSError, match="전원이 꺼짐"):
        install(home, pkg, seen=1)
    monkeypatch.undo()
    assert read_setup(home) == first
    assert install(home, pkg, seen=1).number == 2 and spins(home) == ["탈수 800"]


# 되돌린 까닭과 꺼낼 때의 검사


def test_second_rollback_names_the_change_it_undid(tmp_path, home):
    chain(tmp_path, home, "a", "b")
    rollback(home, seen=2)
    assert rollback(home, seen=3).why == "되돌림: 설치: 기능 a"


def test_every_rollback_names_the_change_it_undid_whatever_came_between(tmp_path, home):
    chain(tmp_path, home, "a", "b")
    rollback(home, seen=2)
    assert chain(tmp_path, home, "c", "a").why == "고침: 기능 a"
    whys = [rollback(home, seen).why for seen in (5, 6, 7)]
    assert whys == ["되돌림: 고침: 기능 a", "되돌림: 설치: 기능 c", "되돌림: 설치: 기능 a"]
    assert read_setup(home).features == ()


def test_feature_the_checker_no_longer_accepts_is_refused_when_opened(tmp_path, home, monkeypatch):
    install(home, package(tmp_path), seen=0)
    monkeypatch.setattr(checker, "MAX_CHARS", 10)
    with unchanged(home), pytest.raises(Refused, match="안전 검사를 통과하지 못해 돌리지 않았습니다"):
        open_feature(home, "soft-spin")


@pytest.mark.parametrize(
    "file, text",
    [
        ("feature.json", "[]"),
        ("feature.json", "{}"),
        ("feature.json", "null"),
        ("feature.json", "{"),
        ("feature.json", b"\xff\xfe"),
        ("feature.json", json.dumps({"appliances": ["dryer"]})),
        ("feature.json", json.dumps({"appliances": 5})),
        ("feature.py", b"\xff\xfe"),
    ],
)
def test_installed_file_broken_behind_a_matching_digest_is_refused_when_opened(tmp_path, home, file, text):
    install(home, package(tmp_path), seen=0)
    put(next(home.rglob(file)).parent, file, text)
    retag(home)
    with unchanged(home), pytest.raises(Refused, match="안전 검사를 통과하지 못해 돌리지 않았습니다"):
        open_feature(home, "soft-spin")


# 제목과 고객의 말의 길이. 세탁기의 기록에 묶음마다 다시 적히므로 끝없이 길면 기록 파일이 수십 MB가 된다


@pytest.mark.parametrize("title, words", [(MAX_TITLE + 1, 5), (1_000_000, 5), (5, MAX_MADE_FROM + 1)])
def test_title_or_words_over_the_limit_are_not_saved(tmp_path, title, words):
    with pytest.raises(ValueError, match=f"제목은 {MAX_TITLE}자, 고객의 말은 {MAX_MADE_FROM}자까지만 됨"):
        save(tmp_path / "made", "soft-spin", "가" * title, CODE.format(rpm=800), [scene()], "말" * words)
    assert not (tmp_path / "made").exists()


def test_title_and_words_at_the_limit_are_saved_and_installed(tmp_path, home):
    pkg = save(tmp_path / "made", "soft-spin", "가" * MAX_TITLE, CODE.format(rpm=800), [scene()], "말" * MAX_MADE_FROM)
    (feature,) = install(home, pkg, seen=0).features
    assert (len(feature.title), len(feature.made_from)) == (MAX_TITLE, MAX_MADE_FROM)


@pytest.mark.parametrize("field, length, where", [("title", MAX_TITLE + 1, "제목"), ("title", 1_000_000, "제목"), ("madeFrom", MAX_MADE_FROM + 1, "고객의 말")])
def test_package_with_a_title_or_words_over_the_limit_is_refused(tmp_path, home, field, length, where):
    with pytest.raises(Refused, match=f"설치할 수 없는 꾸러미입니다: 기능 소개의 {where}이 없거나 잘못 적혀 있습니다"):
        install(home, rewrite(package(tmp_path), **{field: "가" * length}), seen=0)
    assert not home.exists()


def test_long_title_already_in_the_setup_file_is_still_read_and_rolled_back(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    retouch(home, "soft-spin", title="가" * (MAX_TITLE + 1))  # 한계가 없던 때에 넣은 기능. 한계는 새로 받는 꾸러미에만 건다
    assert len(read_setup(home).features[0].title) == MAX_TITLE + 1
    assert rollback(home, seen=1).features == ()


# 기록에 적을 수 없는 글자


def test_reason_that_cannot_be_written_stops_every_change_before_anything_is_written(tmp_path, home):
    install(home, package(tmp_path), seen=0)
    path = home / "setup.json"
    path.write_text(path.read_text(encoding="utf-8").replace("설치: 살살 탈수", "설치: \\ud800"), encoding="utf-8")
    other = package(tmp_path, "quick-rinse", "빠른 헹굼")
    for change in (lambda: install(home, other, seen=1), lambda: rollback(home, seen=1)):
        with unchanged(home), pytest.raises(Refused, match="기록을 읽을 수 없습니다"):  # 새 파일도, 복사한 기능 폴더도 남지 않는다
            change()


# 예전 규칙으로 넣은 이름. 지금의 이름 규칙에 맞지 않아도 세탁기 전체를 못 읽게 하지 않고, 그 기능을 폴더로 여는 자리에서만 거절한다


@pytest.mark.parametrize(
    "field, value",
    [
        ("id", "Second_One"),
        ("id", "QUICK-RINSE"),
        ("id", "nul"),
        ("id", "quick rinse"),
        ("id", "a" * 41),
        ("id", ""),
        ("version", 10_000),
        ("version", 0),
    ],
)
def test_name_the_rule_no_longer_accepts_stops_only_that_feature(tmp_path, home, field, value):
    chain(tmp_path, home, "soft-spin", "quick-rinse")
    retouch(home, "quick-rinse", **{field: value})
    name = value if field == "id" else "quick-rinse"
    assert ids(read_setup(home)) == ["soft-spin", name] and spins(home) == ["탈수 800"]
    with unchanged(home), pytest.raises(Refused, match="안전 검사를 통과하지 못해 돌리지 않았습니다"):
        open_feature(home, name)
    assert ids(install(home, package(tmp_path, "third", "셋째"), seen=2)) == ["soft-spin", name, "third"]
    assert [ids(rollback(home, seen)) for seen in (3, 4)] == [["soft-spin", name], ["soft-spin"]]
    assert strays(tmp_path) == [] and spins(home) == ["탈수 800"]


@pytest.mark.parametrize("name", ["../../escaped", "..\\..\\escaped", "../escaped", "{tmp}/elsewhere"])
def test_stored_name_cannot_lead_outside_the_features_folder(tmp_path, home, name):
    """기록에 적힌 이름이 가리키는 곳에 지문까지 맞는 파일을 놓아 두어도 꺼내 오지 않고, 그 뒤의 어떤 일도 그곳을 건드리지 않는다."""
    name = name.format(tmp=tmp_path.as_posix())
    (feature,) = install(home, package(tmp_path), seen=0).features
    planted = home / "features" / name / f"v1-{feature.digest[:8]}"
    shutil.copytree(next(home.rglob("feature.py")).parent, planted)
    retouch(home, "soft-spin", id=name)
    assert ids(read_setup(home)) == [name]
    with unchanged(tmp_path), pytest.raises(Refused, match="안전 검사를 통과하지 못해 돌리지 않았습니다"):
        open_feature(home, name)
    outside = strays(tmp_path)
    with unchanged(planted):
        assert ids(install(home, package(tmp_path, "quick-rinse", "빠른 헹굼"), seen=1)) == [name, "quick-rinse"]
        assert [ids(rollback(home, seen)) for seen in (2, 3)] == [[name], []]
    assert strays(tmp_path) == outside


def test_stored_digest_cannot_point_at_another_folder(tmp_path, home):
    """지문의 앞 여덟 글자도 폴더 이름에 들어간다. 다른 폴더를 가리키게 적어도 그 글이 그곳 파일의 지문일 수는 없어 꺼내지 않는다."""
    install(home, package(tmp_path), seen=0)
    shutil.copytree(next(home.rglob("feature.py")).parent, home / "features" / "x")
    retouch(home, "soft-spin", digest="/../../x")
    with unchanged(tmp_path), pytest.raises(Refused, match="돌리지 않았습니다"):
        open_feature(home, "soft-spin")


# 꾸러미 탓과 프로그램 탓. 꾸러미를 읽고 모양을 따지다 틀린 것만 꾸러미 탓으로 돌리고, 프로그램의 오류와 잘못 부른 것은 그대로 드러낸다


def test_program_error_while_running_the_scenes_is_not_blamed_on_the_package(tmp_path, home, monkeypatch):
    def broken(*_):
        raise TypeError("프로그램 안의 오류")

    monkeypatch.setattr("core.setup.run_scenes", broken)
    with pytest.raises(TypeError, match="프로그램 안의 오류"):
        install(home, package(tmp_path), seen=0)
    assert not home.exists()


def test_package_place_given_as_text_is_the_callers_mistake(tmp_path, home):
    with pytest.raises(TypeError):
        install(home, str(package(tmp_path)), seen=0)
    assert not home.exists()


@pytest.mark.parametrize(
    "where, fields",
    [
        ("scene", {"title": None}),
        ("scene", {"title": "\ud800"}),  # 거절하는 말에 그대로 들어가면 그 말을 적을 수 없다
        ("step", {"rpm": "800"}),  # 견줄 때 죽는다
        ("step", {"rpm": [[1], [2]]}),
        ("step", {"rpm": 10**400}),  # 글로 바꾸다가 죽는다
        ("start", {"hour": 14.5}),  # 시각을 적다가 죽는다
        ("start", {"events": [[3.5, "door_open"]]}),
    ],
)
def test_scene_that_would_break_the_run_is_refused_before_it_runs(tmp_path, home, where, fields):
    """core.scenes는 읽어 주지만 돌려 보다가 죽는 장면. 돌려 보는 쪽의 오류는 그대로 올려 보내므로 그 전에 걸러야 한다."""
    bad = scene()
    {"scene": bad, "start": bad["start"], "step": bad["expect"]["steps"][1]}[where].update(fields)
    with pytest.raises(Refused, match="설치할 수 없는 꾸러미입니다: 2번째 장면이 잘못 적혀 있습니다"):
        install(home, put(package(tmp_path), "scenes.json", json.dumps([scene(), bad])), seen=0)
    assert not home.exists()


def test_scene_without_a_title_is_refused_before_it_runs(tmp_path, home):
    untitled = {key: value for key, value in scene().items() if key != "title"}
    with pytest.raises(Refused, match="설치할 수 없는 꾸러미입니다: 1번째 장면이 잘못 적혀 있습니다"):
        install(home, put(package(tmp_path), "scenes.json", json.dumps([untitled])), seen=0)
    assert not home.exists()


# 기다려도 소용없는 때와, 기다리는 동안의 다른 세탁기


def test_setup_file_that_can_never_be_read_is_refused_without_waiting(home, monkeypatch):
    (home / "setup.json").mkdir(parents=True)  # 그 자리에 폴더가 있으면 기다려도 풀리지 않는다
    rests = []
    monkeypatch.setattr(time, "sleep", rests.append)
    with pytest.raises(Refused, match="기록을 읽을 수 없습니다"):
        read_setup(home)
    assert rests == []


def test_waiting_for_a_busy_setup_file_does_not_hold_up_another_washer(tmp_path, home, monkeypatch):
    install(home, package(tmp_path), seen=0)
    install(tmp_path / "옆집", package(tmp_path, "quick-rinse", "빠른 헹굼"), seen=0)
    read, read_next_door = Path.read_bytes, []

    def busy(path):
        if path == home / "setup.json":
            raise PermissionError("다른 프로그램이 잡고 있음")
        return read(path)

    def rest(_):  # 쉬는 동안 옆집 세탁기를 다른 실에서 읽어 본다
        reader = threading.Thread(target=read_setup, args=(tmp_path / "옆집",))
        reader.start()
        reader.join(1)
        read_next_door.append(not reader.is_alive())

    monkeypatch.setattr(Path, "read_bytes", busy)
    monkeypatch.setattr(time, "sleep", rest)
    with pytest.raises(Refused, match="기록을 읽을 수 없습니다"):
        read_setup(home)
    assert read_next_door and all(read_next_door)


def test_version_that_was_once_installed_can_still_be_read(tmp_path, home):
    """쓰던 기능을 고칠 때, 바뀌었거나 되돌린 버전도 찾아볼 수 있어야 한다."""
    install(home, package(tmp_path, rpm=800), 0)
    install(home, package(tmp_path, rpm=600), 1)  # 같은 이름의 다음 버전으로 바뀌었다
    rollback(home, 2)
    rollback(home, 3)  # 세탁기에는 이제 아무것도 없다
    assert read_setup(home).features == ()
    first, code, scenes = read_past(home, "soft-spin", 1)
    second, other, _ = read_past(home, "soft-spin", 2)
    assert (first.version, first.title, "800" in code, scenes[0]["title"]) == (1, "살살 탈수", True, "낮")
    assert second.version == 2 and "600" in other
    with pytest.raises(Refused, match="넣은 적이 없는"):
        read_past(home, "soft-spin", 3)
    with pytest.raises(Refused, match="넣은 적이 없는"):
        read_past(home, "other", 1)
    folder = next((home / "features" / "soft-spin").glob("v1-*"))
    (folder / "feature.py").write_text("def feature(washer):\n    washer.spin(1400, 60)\n", encoding="utf-8")
    with pytest.raises(Refused, match="바뀌어"):  # 넣은 뒤에 누가 고친 파일은 믿지 않는다
        read_past(home, "soft-spin", 1)
