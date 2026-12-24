"""함께 쓰는 설치 기록부. 두 사람이 같은 순간에 넣거나 되돌려도 한 사람만 들어가는가.

앞쪽 시험은 데이터베이스 없이 돈다. 확인과 저장을 한 번에 하는 기록부(Shared)와 따로 하는 기록부(Careless)를 견주어,
install()과 rollback()이 기록부의 대답을 그대로 믿고 움직이는지 본다.
뒤쪽 시험(test_real_database_*)은 UP_TEST_DATABASE_URL을 준 때만 돈다. 진짜 PostgreSQL에 연결 둘을 잇고 같은 순간에 바꾼다.
시험마다 다른 가전 이름을 쓰고, 넣은 줄은 끝에 지운다.
"""

import os
import threading
import uuid
from dataclasses import replace
from pathlib import Path

import psycopg
import pytest

from core.package import save
from core.setup import ON_DISK, UNREAD, Refused, Setup, install, open_feature, read_setup, rollback
from maker.recorded import Recorded
from screen.home import Home
from screen.machine import Machine
from store import installs
from store.installs import Installs, name_of
from store.journal import SCHEMA

ROUNDS = 100
CODE = "def feature(washer):\n    washer.rinse(2)\n    washer.spin({rpm}, 5)\n"
real = pytest.mark.skipif(not os.environ.get("UP_TEST_DATABASE_URL"), reason="UP_TEST_DATABASE_URL을 준 때만 진짜 PostgreSQL로 본다")


def package(tmp_path: Path, name: str = "soft-spin", title: str = "살살 탈수", rpm: int = 800) -> Path:
    steps = [{"do": "rinse", "times": 2}, {"do": "spin", "rpm": rpm, "minutes": 5}]
    scene = {"title": "낮", "start": {"hour": 14, "weekday": "수", "load_kg": 4, "events": []}, "expect": {"steps": steps}}
    return save(tmp_path / "made", name, title, CODE.format(rpm=rpm), [scene], "고객의 말")


class Shared:
    """확인과 저장을 한 번에 하는 기록부. 데이터베이스가 한 문장으로 하는 일을 잠금 하나로 흉내 낸다."""

    shared = True

    def __init__(self) -> None:
        self.kept: tuple[Setup, ...] = (Setup(),)
        self.lock = threading.Lock()

    def history(self, home: Path) -> tuple[Setup, ...]:
        return self.kept

    def swap(self, home: Path, now: Setup, new: Setup, by: str = "") -> bool:
        with self.lock:
            if self.kept[-1].number != now.number:
                return False
            self.kept = (*self.kept, replace(new, by=by))
            return True


class Careless(Shared):
    """읽고 나서 따로 쓰는 기록부. 그 사이 누가 바꿨는지 보지 않고 덮어쓴다."""

    def swap(self, home: Path, now: Setup, new: Setup, by: str = "") -> bool:
        with self.lock:
            self.kept = (*self.kept[: now.number + 1], replace(new, by=by))
            return True


class Together:
    """두 사람이 같은 묶음을 읽은 뒤에야 다음으로 가게 하는 기록부. 진짜 기록부를 감싸며, 한 사람이 한 번 쓰고 버린다.

    이렇게 맞추지 않으면 한 사람이 다 끝낸 뒤에 다른 사람이 읽어서, 확인과 저장 사이에 끼어드는 경우를 시험하지 못한다.
    """

    shared = True

    def __init__(self, book, gate: threading.Barrier) -> None:
        self.book, self.gate, self.first = book, gate, True

    def history(self, home: Path) -> tuple[Setup, ...]:
        history = self.book.history(home)
        if self.first:
            self.first = False
            self.gate.wait(timeout=20)
        return history

    def swap(self, home: Path, now: Setup, new: Setup, by: str = "") -> bool:
        return self.book.swap(home, now, new, by)


def at_once(*jobs) -> list:
    """일들을 스레드 하나씩에 맡겨 같은 순간에 시작한다. 일마다 돌려준 값이나, 거절당했으면 그 Refused를 차례대로 준다."""
    outcomes: list = [None] * len(jobs)

    def run(number: int, job) -> None:
        try:
            outcomes[number] = job()
        except Refused as refused:
            outcomes[number] = refused

    threads = [threading.Thread(target=run, args=(number, job)) for number, job in enumerate(jobs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert not any(thread.is_alive() for thread in threads)
    return outcomes


def race_installs(home: Path, books: tuple, packages: tuple[Path, Path], names: tuple[str, str] = ("엄마", "아빠")) -> list:
    """두 사람이 같은 묶음을 보고 같은 순간에 서로 다른 기능을 넣는다."""
    seen = read_setup(home, book=books[0]).number
    gate = threading.Barrier(2)
    return at_once(*(lambda book=book, pkg=pkg, by=by: install(home, pkg, seen, book=Together(book, gate), by=by) for book, pkg, by in zip(books, packages, names)))


def race_rollbacks(home: Path, books: tuple, names: tuple[str, str] = ("엄마", "아빠")) -> list:
    """두 사람이 같은 묶음을 보고 같은 순간에 되돌리기를 누른다."""
    seen = read_setup(home, book=books[0]).number
    gate = threading.Barrier(2)
    return at_once(*(lambda book=book, by=by: rollback(home, seen, book=Together(book, gate), by=by) for book, by in zip(books, names)))


def winners(outcomes: list) -> list[Setup]:
    return [outcome for outcome in outcomes if isinstance(outcome, Setup)]


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "washer"


# 기록부를 바꿔 끼워도 설치와 되돌리기는 그대로다 ------------------------------------


def test_install_and_rollback_work_the_same_with_a_shared_book(tmp_path, home):
    book = Shared()
    first = install(home, package(tmp_path), 0, book=book, by="엄마")
    second = install(home, package(tmp_path, "hard-spin", "센 탈수", 1000), first.number, book=book, by="아빠")
    assert [feature.id for feature in second.features] == ["soft-spin", "hard-spin"]
    assert [setup.by for setup in second.history] == ["", "엄마", "아빠"]
    back = rollback(home, second.number, book=book, by="엄마")
    assert ([feature.id for feature in back.features], back.why, back.by) == (["soft-spin"], "되돌림: 설치: 센 탈수", "엄마")
    assert read_setup(home, book=book) == back and len(read_setup(home, book=book).history) == 4


def test_shared_book_keeps_the_record_and_the_folder_keeps_only_the_feature_files(tmp_path, home):
    book = Shared()
    install(home, package(tmp_path), 0, book=book)
    assert not (home / "setup.json").exists() and read_setup(home).features == ()  # 파일 기록부는 아무것도 모른다
    assert callable(open_feature(home, "soft-spin", book=book))  # 기능 파일은 세탁기 폴더에서 꺼낸다
    with pytest.raises(Refused, match="세탁기에 없는 기능"):
        open_feature(home, "soft-spin")


def test_stale_change_says_who_changed_the_washer_and_what(tmp_path, home):
    book = Shared()
    seen = read_setup(home, book=book).number
    install(home, package(tmp_path), seen, book=book, by="엄마")
    with pytest.raises(Refused) as refused:
        install(home, package(tmp_path, "hard-spin", "센 탈수", 1000), seen, book=book, by="아빠")
    assert str(refused.value) == "그 사이 엄마 님이 세탁기의 기능을 바꿨습니다(설치: 살살 탈수). 지금 모습을 보고 다시 정해 주세요."
    assert [feature.id for feature in read_setup(home, book=book).features] == ["soft-spin"]


def test_stale_change_without_a_name_keeps_the_plain_words(tmp_path, home):
    book = Shared()
    install(home, package(tmp_path), 0, book=book)
    with pytest.raises(Refused) as refused:
        rollback(home, 0, book=book)
    assert str(refused.value) == "그 사이 세탁기의 기능이 바뀌었습니다. 지금 모습을 보고 다시 정해 주세요."


def test_book_that_says_no_at_the_last_moment_is_believed(tmp_path, home):
    """읽을 때는 같았는데 저장할 때 달라져 있었다. 기록부가 안 된다고 하면 넣었다고 하지 않는다."""
    book = Shared()
    late = Shared.swap

    def slipped_in(self, home, now, new, by=""):
        self.kept = (*self.kept, replace(Setup(now.number + 1, (), now.number, "설치: 먼저 온 것"), by="아빠"))
        return late(self, home, now, new, by)

    book.swap = slipped_in.__get__(book)
    with pytest.raises(Refused, match="그 사이 아빠 님이 세탁기의 기능을 바꿨습니다"):
        install(home, package(tmp_path), 0, book=book, by="엄마")
    assert [setup.why for setup in book.kept] == ["처음", "설치: 먼저 온 것"]


# 같은 순간에 100번 -------------------------------------------------------------


def test_100_simultaneous_installs_let_exactly_one_in_each_time(tmp_path, home):
    book = Shared()
    packages = (package(tmp_path), package(tmp_path, "hard-spin", "센 탈수", 1000))
    both = 0
    for number in range(1, ROUNDS + 1):
        outcomes = race_installs(home, (book, book), packages)
        both += len(winners(outcomes)) == 2
        assert len(winners(outcomes)) == 1, f"{number}번째에 {len(winners(outcomes))}명이 들어갔다고 들음"
        lost = next(outcome for outcome in outcomes if isinstance(outcome, Refused))
        assert "님이 세탁기의 기능을 바꿨습니다" in str(lost)
        assert read_setup(home, book=book).number == number  # 들어간 한 사람의 것만 적혔다
    assert both == 0


def test_book_that_reads_then_writes_separately_lets_both_in_every_time(tmp_path, home):
    """견주어 보는 시험. 확인과 저장을 따로 하면 위의 시험이 100번 모두 잡아낸다: 둘 다 넣었다고 듣고 한 사람의 기능은 사라진다."""
    book = Careless()
    packages = (package(tmp_path), package(tmp_path, "hard-spin", "센 탈수", 1000))
    both = 0
    for _ in range(ROUNDS):
        outcomes = race_installs(home, (book, book), packages)
        both += len(winners(outcomes)) == 2
        book.kept = (Setup(),)
    assert both == ROUNDS


def test_100_simultaneous_rollbacks_undo_exactly_one_install_each_time(tmp_path, home):
    book = Shared()
    base = install(home, package(tmp_path), 0, book=book)
    extra = package(tmp_path, "hard-spin", "센 탈수", 1000)
    for number in range(1, ROUNDS + 1):
        install(home, extra, read_setup(home, book=book).number, book=book)
        outcomes = race_rollbacks(home, (book, book))
        assert len(winners(outcomes)) == 1, f"{number}번째에 {len(winners(outcomes))}명이 되돌렸다고 들음"
        assert read_setup(home, book=book).features == base.features  # 한 번만 되돌려져, 먼저 넣어 둔 기능은 남아 있다
    assert len(read_setup(home, book=book).history) == 2 + 2 * ROUNDS


def test_100_rollbacks_in_a_row_walk_back_to_the_empty_washer(tmp_path, home):
    book = Shared()
    for number in range(ROUNDS):
        install(home, package(tmp_path, f"spin-{number}", f"탈수 {number}", 400 + 10 * (number % 80)), number, book=book)
    for number in range(ROUNDS, 0, -1):
        back = rollback(home, read_setup(home, book=book).number, book=book)
        assert len(back.features) == number - 1
    with pytest.raises(Refused, match="되돌릴 것이 없습니다"):
        rollback(home, read_setup(home, book=book).number, book=book)


# 데이터베이스가 이어지지 않을 때 -------------------------------------------------


def test_unreachable_database_refuses_instead_of_showing_an_empty_washer(home, monkeypatch):
    tries, clock = [], [0.0]

    def down(*_, **__):
        tries.append(clock[0])
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(psycopg, "connect", down)
    book = Installs("postgresql://nowhere/up", "washer", clock=lambda: clock[0])
    with pytest.raises(Refused, match=UNREAD):
        read_setup(home, book=book)
    with pytest.raises(Refused, match=UNREAD):
        read_setup(home, book=book)
    assert len(tries) == 1 and book.trouble  # 잠깐은 다시 잇지 않는다. 화면을 그릴 때마다 꺼진 데이터베이스를 기다리지 않는다
    clock[0] += installs.REST + 1
    with pytest.raises(Refused, match=UNREAD):
        read_setup(home, book=book)
    assert len(tries) == 2


def test_unreachable_database_never_falls_back_to_the_file(tmp_path, home, monkeypatch):
    install(home, package(tmp_path), 0)  # 파일에는 기능이 하나 있다
    monkeypatch.setattr(psycopg, "connect", lambda *_, **__: (_ for _ in ()).throw(psycopg.OperationalError("down")))
    book = Installs("postgresql://nowhere/up", "washer")
    with pytest.raises(Refused, match=UNREAD):
        install(home, package(tmp_path, "hard-spin", "센 탈수", 1000), 1, book=book)
    assert [feature.id for feature in read_setup(home).features] == ["soft-spin"] and len(read_setup(home).history) == 2


def test_washer_still_runs_the_standard_course_while_the_database_is_down(home, monkeypatch):
    monkeypatch.setattr(psycopg, "connect", lambda *_, **__: (_ for _ in ()).throw(psycopg.OperationalError("down")))
    machine = Machine(home, book=Installs("postgresql://nowhere/up", "washer"))
    assert [course.id for course in machine.courses()][0] == "normal" and not any(course.mine for course in machine.courses())
    assert machine.undo() == UNREAD


def test_database_is_not_used_when_it_is_switched_off(tmp_path, monkeypatch):
    monkeypatch.setenv("UP_DATABASE_URL", "off")
    assert installs.connected(tmp_path / "washer") is None


def test_another_folder_is_another_washer(tmp_path):
    assert name_of(installs.ROOT / "home" / "washer") == "washer"
    one, two = name_of(tmp_path / "a" / "washer"), name_of(tmp_path / "b" / "washer")
    assert one != two and "washer" not in (one, two) and one.startswith("washer-")


# 화면: 가족 둘이 같은 세탁기를 본다 ------------------------------------------------


def offered(tmp_path: Path, book, who: str, text: str) -> Home:
    home = Home(tmp_path, Recorded(), book=book, who=who)
    home.say(text)
    for _ in range(4):  # 되물으면 준비된 대답의 첫 번째 것으로 답한다
        if home.offer or not home.talk:
            break
        home.say(home.view()["phone"]["chips"][0])
    assert home.offer, home.messages[-1]
    return home


def test_two_phones_on_one_washer_only_the_first_yes_goes_in(tmp_path):
    book = Shared()
    mom, dad = offered(tmp_path, book, "엄마", "밤에는 살살 탈수해 줘."), offered(tmp_path, book, "아빠", "운동복은 따로 관리해 줘.")
    seen = (mom.view()["phone"]["seen"], dad.view()["phone"]["seen"])
    assert seen[0] == seen[1]
    assert mom.approve(seen[0]).startswith("세탁기에 넣었어요.")
    told = dad.approve(seen[1])
    assert told.startswith("그 사이 엄마 님이 세탁기의 기능을 바꿨습니다(설치: ") and dad.offer  # 제안은 그대로 남아, 보고 다시 정할 수 있다
    assert dad.approve(dad.view()["phone"]["seen"]).startswith("세탁기에 넣었어요.")
    assert [setup.by for setup in read_setup(tmp_path / "washer", book=book).history] == ["", "엄마", "아빠"]
    assert [course.id for course in mom.machine.courses()] == [course.id for course in dad.machine.courses()]  # 두 휴대폰이 같은 세탁기를 본다
    assert sum(course.mine for course in mom.machine.courses()) == 2


def test_undo_from_another_phone_is_recorded_with_that_name(tmp_path):
    book = Shared()
    mom = offered(tmp_path, book, "엄마", "밤에는 살살 탈수해 줘.")
    mom.approve(mom.view()["phone"]["seen"])
    dad = Home(tmp_path, Recorded(), book=book, who="  아빠\n")
    assert dad.view()["phone"]["can_undo"] and dad.undo(dad.view()["phone"]["seen"]).startswith("되돌렸어요.")
    last = read_setup(tmp_path / "washer", book=book)
    assert (last.by, last.why.split(":")[0], last.features) == ("아빠", "되돌림", ())
    assert mom.undo(mom.shown).startswith("그 사이 아빠 님이 세탁기의 기능을 바꿨습니다(되돌림: 설치: ")  # 엄마의 화면은 아직 예전 모습이다


# 진짜 PostgreSQL -----------------------------------------------------------------


@pytest.fixture
def database():
    """시험이 쓸 가전 이름을 지어 주고, 끝나면 그 이름으로 넣은 줄을 모두 지운다."""
    url = os.environ["UP_TEST_DATABASE_URL"]
    names: list[str] = []
    books: list[Installs] = []

    def book(name: str) -> Installs:
        if name not in names:
            names.append(name)
        books.append(Installs(url, name))
        return books[-1]

    with psycopg.connect(url, autocommit=True) as link:
        link.execute(SCHEMA.read_text(encoding="utf-8"))
    yield lambda: f"test-{uuid.uuid4().hex[:12]}", book
    for made in books:
        made.close()
    with psycopg.connect(url, autocommit=True) as link:
        link.execute("DELETE FROM installs WHERE appliance = ANY(%s)", (names,))
        link.execute("DELETE FROM appliances WHERE id = ANY(%s)", (names,))


def rows(name: str) -> tuple[int, list]:
    """가전의 지금 번호와, 적힌 일들(번호, 한 일, 승낙한 사람)."""
    with psycopg.connect(os.environ["UP_TEST_DATABASE_URL"], autocommit=True) as link:
        version = link.execute("SELECT setup_version FROM appliances WHERE id = %s", (name,)).fetchone()
        done = link.execute("SELECT setup_version, action, approved_by FROM installs WHERE appliance = %s ORDER BY 1", (name,)).fetchall()
    return (version[0] if version else -1), done


@real
def test_real_database_keeps_the_setup_and_who_changed_it(tmp_path, home, database):
    fresh, book = database
    name = fresh()
    mine, other = book(name), book(name)
    assert read_setup(home, book=mine).history == (Setup(),) and rows(name) == (-1, [])  # 읽기만 해서는 아무것도 만들지 않는다
    first = install(home, package(tmp_path), 0, book=mine, by="엄마")
    second = install(home, package(tmp_path, "hard-spin", "센 탈수", 1000), first.number, book=other, by="아빠")
    back = rollback(home, second.number, book=mine, by="엄마")
    assert read_setup(home, book=other) == back and [feature.id for feature in back.features] == ["soft-spin"]
    assert [(setup.why, setup.by) for setup in read_setup(home, book=other).history] == [
        ("처음", ""),
        ("설치: 살살 탈수", "엄마"),
        ("설치: 센 탈수", "아빠"),
        ("되돌림: 설치: 센 탈수", "엄마"),
    ]
    assert rows(name) == (3, [(0, "처음", ""), (1, "설치", "엄마"), (2, "설치", "아빠"), (3, "되돌림", "엄마")])
    assert callable(open_feature(home, "soft-spin", book=other)) and not (home / "setup.json").exists()


@real
def test_real_database_one_statement_lets_only_one_of_two_swaps_in_100_times(home, database):
    """기록부의 한 문장만 본다. 연결 둘이 같은 번호를 보고 같은 순간에 바꾼다."""
    fresh, book = database
    name = fresh()
    books = (book(name), book(name))
    for made in books:
        made.history(home)  # 미리 이어 둔다
    for number in range(ROUNDS):
        now = read_setup(home, book=books[0])
        assert now.number == number
        gate = threading.Barrier(2)

        def swap(made: Installs, by: str, now: Setup = now, gate: threading.Barrier = gate) -> bool:
            gate.wait(timeout=20)
            return made.swap(home, now, Setup(now.number + 1, (), now.number, f"설치: {by}의 기능"), by)

        said = at_once(lambda: swap(books[0], "엄마"), lambda: swap(books[1], "아빠"))
        assert sorted(said) == [False, True], f"{number + 1}번째: {said}"
    version, done = rows(name)
    assert version == ROUNDS and [number for number, _, _ in done] == list(range(ROUNDS + 1))


@real
def test_real_database_100_simultaneous_installs_let_exactly_one_in_each_time(tmp_path, home, database):
    fresh, book = database
    name = fresh()
    books = (book(name), book(name))
    packages = (package(tmp_path), package(tmp_path, "hard-spin", "센 탈수", 1000))
    wins = {"엄마": 0, "아빠": 0}
    for number in range(1, ROUNDS + 1):
        outcomes = race_installs(home, books, packages)
        assert len(winners(outcomes)) == 1, f"{number}번째에 {len(winners(outcomes))}명이 들어갔다고 들음"
        won, lost = winners(outcomes)[0], next(outcome for outcome in outcomes if isinstance(outcome, Refused))
        wins[won.by] += 1
        assert str(lost).startswith(f"그 사이 {won.by} 님이 세탁기의 기능을 바꿨습니다(")
        assert read_setup(home, book=books[1]) == won  # 진 사람의 연결로 읽어도 이긴 사람의 묶음이다
    version, done = rows(name)
    assert version == ROUNDS and len(done) == ROUNDS + 1 and sum(wins.values()) == ROUNDS
    assert [by for _, _, by in done[1:]].count("엄마") == wins["엄마"]


@real
def test_real_database_100_rollbacks_without_an_error(tmp_path, home, database):
    """넣고, 두 사람이 같은 순간에 되돌린다. 한 번만 되돌려지고, 100번 모두 뜻밖의 오류가 없다."""
    fresh, book = database
    name = fresh()
    books = (book(name), book(name))
    base = install(home, package(tmp_path), 0, book=books[0], by="엄마")
    extra = package(tmp_path, "hard-spin", "센 탈수", 1000)
    for number in range(1, ROUNDS + 1):
        install(home, extra, read_setup(home, book=books[1]).number, book=books[1], by="아빠")
        outcomes = race_rollbacks(home, books)
        assert len(winners(outcomes)) == 1, f"{number}번째에 {len(winners(outcomes))}명이 되돌렸다고 들음"
        assert read_setup(home, book=books[0]).features == base.features
    version, done = rows(name)
    assert version == 1 + 2 * ROUNDS and [action for _, action, _ in done].count("되돌림") == ROUNDS


@real
def test_real_database_takes_over_the_history_kept_in_the_file_once(tmp_path, home, database):
    fresh, book = database
    name = fresh()
    first = install(home, package(tmp_path), 0)
    install(home, package(tmp_path, "hard-spin", "센 탈수", 1000), first.number)
    on_file = rollback(home, 2)
    kept = (home / "setup.json").read_bytes()
    moved = read_setup(home, book=book(name))
    assert moved == on_file and moved.history == on_file.history  # 지난 기록까지 그대로 옮겨 왔다
    assert (home / "setup.json").read_bytes() == kept  # 파일은 그대로 둔다
    again = install(home, package(tmp_path, "hard-spin", "센 탈수", 1000), moved.number, book=book(name), by="엄마")
    assert again.number == 4 and read_setup(home).number == 3  # 옮긴 뒤로는 데이터베이스에만 적힌다
    assert read_setup(home, book=book(name)) == again and rows(name)[0] == 4  # 다시 읽어도 파일을 또 옮기지 않는다
    assert read_setup(home) == on_file and len(ON_DISK.history(home)) == 4


@real
def test_real_database_broken_file_is_not_taken_for_an_empty_washer(home, database):
    fresh, book = database
    name = fresh()
    home.mkdir(parents=True)
    (home / "setup.json").write_text("[{", encoding="utf-8")
    with pytest.raises(Refused, match=UNREAD):
        read_setup(home, book=book(name))
    assert rows(name) == (-1, [])
