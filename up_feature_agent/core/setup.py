"""설치와 되돌리기. 고객이 승낙한 기능만 세탁기에 넣고, 한 번에 되돌린다.

세탁기 한 대가 폴더 하나다(home). 기능 파일은 그 폴더에 통째로 복사해 둔다.
지금 들어 있는 기능과 지난 기록은 기록부(book)에 적는다. 기록부는 둘이다.
  - OnDisk: 폴더의 setup.json. 프로그램 하나가 세탁기 하나를 볼 때 쓴다. 따로 주지 않으면 이것이다.
  - store.installs.Installs: PostgreSQL. 가족 여럿이 저마다의 화면으로 같은 세탁기를 볼 때 쓴다(BUILD 02).
어느 기록부든 고객이 본 번호(seen)와 지금 번호가 같을 때만 바꾼다. 함께 쓰는 기록부는 그 확인과 저장을 한 문장으로 해서,
두 사람이 같은 순간에 넣어도 한 사람만 들어간다.
설치할 때마다 검사와 시험을 처음부터 다시 하고, 돌릴 때는 파일이 그 뒤에 바뀌지 않았는지 본다.
꾸러미는 누구나 손댈 수 있는 자료다. 거기 적힌 이름과 버전도 그대로 믿지 않고 확인한 뒤에야 폴더 이름으로 쓴다.
서명은 BUILD 02의 꾸러미 보관에서 한다.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from core.checker import Rejected, load
from core.package import MAX_MADE_FROM, MAX_TITLE, NAME, RESERVED
from core.scenes import read_scene, run_scenes

FILES = ("feature.json", "feature.py", "scenes.json")
MAX_VERSION = 9999  # 버전도 폴더 이름이 되므로 끝없이 길어지지 못하게 한다
MAX_WHY = 200  # 거절하는 말에 덧붙이는 까닭의 길이. 꾸러미에 적힌 것이 그대로 들어가므로 끝없이 길어지지 못하게 한다
BROKEN = (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError)  # 없거나 잘못 적힌 파일을 읽다가 나는 것
WAITS = (0.01, 0.02, 0.04, 0.08, 0.15)  # 바쁜 파일을 다시 해 보기 전에 쉬는 시간. 모두 더해 0.3초
UNSAFE = "지금의 안전 검사를 통과하지 못해 돌리지 않았습니다. 원하는 기능을 다시 말해 주세요."
UNREAD = "세탁기에 넣은 기능의 기록을 읽을 수 없습니다. 잠시 뒤에 다시 해 주세요."  # 고객이 읽는 글이라 파일이나 데이터베이스의 이름을 적지 않는다
_lock = threading.Lock()
_copy = threading.Lock()  # 기능 파일을 세탁기 폴더에 복사하는 동안 잡는다
_file = threading.Lock()  # setup.json을 읽거나 바꿔 끼우는 짧은 동안만 잡는다


class Refused(Exception):
    """설치하거나 되돌릴 수 없다. 세탁기는 그대로다."""


class _Wrong(ValueError):
    """꾸러미에서 잘못 적힌 곳과 까닭. 이 글은 거절하는 말에 그대로 들어가 고객에게 보인다."""


@dataclass(frozen=True)
class Installed:
    id: str
    version: int
    title: str
    made_from: str
    digest: str


@dataclass(frozen=True)
class Setup:
    """세탁기에 들어 있는 기능의 묶음. 바뀔 때마다 번호가 하나씩 는다."""

    number: int = 0
    features: tuple[Installed, ...] = ()
    before: int | None = None  # 되돌리면 이 번호의 모습이 된다
    why: str = "처음"
    history: tuple[Setup, ...] = field(default=(), repr=False)
    by: str = ""  # 누가 바꿨나. 함께 쓰는 기록부만 적어 둔다

    def get(self, name: str) -> Installed | None:
        return next((feature for feature in self.features if feature.id == name), None)


class OnDisk:
    """세탁기 폴더의 setup.json에 적는 기록부. 묶음이 바뀔 때마다 지난 기록까지 통째로 다시 쓴다."""

    shared = False  # 다른 프로그램과 함께 쓰지 않는다. 차례는 이 프로그램 안에서 지킨다(_lock)

    def history(self, home: Path) -> tuple[Setup, ...]:
        """처음부터 지금까지의 묶음. 읽을 수 없으면 Refused. 계속 그러면 setup.json이 망가진 것이다."""
        path = home / "setup.json"
        if not path.exists():
            return (Setup(),)
        try:
            cards = json.loads(_patiently(path.read_bytes, path))
            history = tuple(from_card(card, number) for number, card in enumerate(cards))
            history[-1]  # 묶음이 하나도 없는 파일은 읽지 못한 것이다
            return history
        except BROKEN as error:
            raise Refused(UNREAD) from error

    def swap(self, home: Path, now: Setup, new: Setup, by: str = "") -> bool:
        """다 쓴 새 파일로 한 번에 바꿔, 도중에 꺼져도 반쯤 적힌 파일이 남지 않게 한다. 누가 바꿨는지(by)는 적지 않는다."""
        cards = [to_card(old) for old in (*now.history, new)]
        home.mkdir(parents=True, exist_ok=True)
        draft = home / "setup.json.new"
        draft.write_text(json.dumps(cards, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        _patiently(lambda: os.replace(draft, home / "setup.json"), home / "setup.json")
        return True


ON_DISK = OnDisk()


def read_setup(home: Path, *, book=None) -> Setup:
    """지금 들어 있는 것과 지난 기록. 기록을 읽을 수 없으면 Refused. 빈 세탁기로 여기면 넣어 둔 기능을 잊게 된다."""
    history = (book or ON_DISK).history(home)
    return replace(history[-1], history=history)


def install(home: Path, package: Path, seen: int, *, book=None, by: str = "") -> Setup:
    """꾸러미를 세탁기에 넣는다. seen은 고객이 보고 승낙한 묶음의 번호. 그 사이 바뀌었으면 넣지 않는다.

    book은 묶음을 적는 기록부(주지 않으면 폴더의 setup.json), by는 승낙한 사람이다.
    """
    book = book or ON_DISK
    with _turn(book):
        now = _same(home, seen, book)
        paths = [package / name for name in FILES]  # 꾸러미 자리를 잘못 넘긴 것은 부른 쪽의 실수다. 아래에서 꾸러미 탓으로 바뀌지 않게 먼저 한다
        try:  # 꾸러미를 읽고 모양을 따진다. 여기서 틀린 것은 모두 꾸러미 탓이고, 세탁기에는 아직 아무것도 쓰지 않았다
            files = {path.name: path.read_bytes() for path in paths}
            new = _card(json.loads(files["feature.json"]), _digest(files))
            code, scenes = files["feature.py"].decode("utf-8"), _scenes(json.loads(files["scenes.json"]))
        except BROKEN as error:
            where = error if isinstance(error, _Wrong) else "기능 파일이 없거나 잘못 적혀 있습니다"
            raise Refused(f"설치할 수 없는 꾸러미입니다: {where}. 원하는 기능을 다시 말해 주세요.") from error
        try:  # 돌려 보다가 난 뜻밖의 오류는 꾸러미 탓이 아니다. 고객에게 다시 말하라고 하지 않고 그대로 올려 보낸다
            failed = [result.title for result in run_scenes(code, scenes) if not result.ok]
        except Rejected as error:
            raise Refused(f"설치할 수 없는 꾸러미입니다: {error}") from error
        if failed or not scenes:
            raise Refused(f"시험을 통과하지 못해 설치하지 않았습니다: {', '.join(failed) or '시험할 장면이 없음'}")
        target = _folder(home, new)
        with _copy:
            if not _holds(target, new.digest):  # 같은 것이 온전히 들어 있으면 손대지 않는다. 지우고 다시 쓰다가 꺼지면 쓰던 기능까지 잃는다
                if target.exists():
                    shutil.rmtree(target)
                target.mkdir(parents=True)
                for name, data in files.items():
                    (target / name).write_bytes(data)
        others = tuple(feature for feature in now.features if feature.id != new.id)
        verb = "고침" if len(others) < len(now.features) else "설치"
        return _write(home, now, Setup(now.number + 1, (*others, new), now.number, f"{verb}: {new.title}"), book, by)


def rollback(home: Path, seen: int, *, book=None, by: str = "") -> Setup:
    """마지막 설치를 되돌린다. 여러 번 부르면 그 전으로 계속 간다. 까닭에는 이번에 되돌린 설치를 적는다(되돌림: 설치: 제목)."""
    book = book or ON_DISK
    with _turn(book):
        now = _same(home, seen, book)
        if now.before is None:
            raise Refused("되돌릴 것이 없습니다.")
        # 되돌아갈 묶음의 바로 다음 번호가 그 묶음을 지금 모습으로 바꾼 설치다. 지금 묶음이 되돌림이어도 그렇다
        past, undone = now.history[now.before], now.history[now.before + 1]
        return _write(home, now, Setup(now.number + 1, past.features, past.before, f"되돌림: {undone.why}"), book, by)


def open_feature(home: Path, name: str, *, book=None) -> Callable:
    """들어 있는 기능을 돌릴 수 있게 꺼낸다. 설치한 뒤에 파일이 바뀌었거나 지금의 규칙에 맞지 않으면 꺼내지 않는다."""
    code, _ = _kept(home, name, book)
    try:
        return load(code)
    except Rejected as error:  # 넣은 뒤에 검사 규칙이 엄격해졌다
        raise Refused(UNSAFE) from error


def read_feature(home: Path, name: str, *, book=None) -> tuple[str, list]:
    """들어 있는 기능의 코드와, 넣을 때 통과한 장면. 꺼낼 수 없으면 open_feature와 같은 까닭으로 Refused."""
    code, files = _kept(home, name, book)
    try:
        return code, _scenes(json.loads(files["scenes.json"]))
    except BROKEN as error:
        raise Refused(UNSAFE) from error


def read_past(home: Path, name: str, version: int, *, book=None) -> tuple[Installed, str, list]:
    """세탁기에 넣었던 기능의 그 버전: 소개, 코드, 넣을 때 통과한 장면. 지금은 빠져 있어도 넣은 적이 있으면 꺼낸다.

    넣은 적이 없거나 파일이 바뀌었으면 Refused. 쓰던 기능을 고칠 때, 되돌린 기능까지 찾아보려고 쓴다.
    """
    history = read_setup(home, book=book).history
    feature = next((one for old in reversed(history) for one in old.features if (one.id, one.version) == (name, version)), None)
    if feature is None:
        raise Refused("세탁기에 넣은 적이 없는 기능입니다.")
    code, files = _held(home, feature)
    try:
        return feature, code, _scenes(json.loads(files["scenes.json"]))
    except BROKEN as error:
        raise Refused(UNSAFE) from error


def _kept(home: Path, name: str, book) -> tuple[str, dict[str, bytes]]:
    """들어 있는 기능의 코드와 세 파일. 설치한 뒤에 파일이 바뀌었으면 꺼내지 않는다."""
    feature = read_setup(home, book=book).get(name)
    if feature is None:
        raise Refused("세탁기에 없는 기능입니다.")
    return _held(home, feature)


def _held(home: Path, feature: Installed) -> tuple[str, dict[str, bytes]]:
    """세탁기 폴더에 놓인 그 기능의 코드와 세 파일."""
    folder = _folder(home, feature)
    try:
        files = {file: (folder / file).read_bytes() for file in FILES}
    except OSError as error:
        raise Refused("기능 파일이 없어 돌리지 않았습니다.") from error
    if _digest(files) != feature.digest:
        raise Refused("설치한 뒤에 기능 파일이 바뀌어 돌리지 않았습니다.")
    try:  # 넣어 둔 소개도 꾸러미를 받을 때처럼 다시 본다. 폴더와 기록을 함께 고쳐 두면 지문만으로는 알 수 없다
        _card(json.loads(files["feature.json"]), feature.digest)
        return files["feature.py"].decode("utf-8"), files
    except BROKEN as error:
        raise Refused(UNSAFE) from error


def _same(home: Path, seen: int, book) -> Setup:
    now = read_setup(home, book=book)
    if now.number != seen:
        raise Refused(_moved(now, seen))
    return now


def _moved(now: Setup, seen: object) -> str:
    """고객이 본 뒤에 세탁기가 바뀌었다고 알리는 말. 누가 바꿨는지 기록부가 알면 그 사람과 바꾼 일을 함께 알린다."""
    newer = type(seen) is int and now.number > seen
    if newer and now.by:
        return f"그 사이 {now.by} 님이 세탁기의 기능을 바꿨습니다({now.why}). 지금 모습을 보고 다시 정해 주세요."
    return "그 사이 세탁기의 기능이 바뀌었습니다. 지금 모습을 보고 다시 정해 주세요."


@contextlib.contextmanager
def _turn(book):
    """묶음을 읽고 바꾸는 동안의 차례. 이 프로그램만 쓰는 기록부는 여기서 차례를 지킨다.

    함께 쓰는 기록부는 차례를 잡지 않는다. 다른 프로그램은 이 잠금을 모르므로, 기록부가 확인과 저장을 한 문장으로 해서 스스로 가린다.
    """
    if getattr(book, "shared", False):
        yield
    else:
        with _lock:
            yield


def _card(card: object, digest: str) -> Installed:
    """feature.json을 확인해 이름표로 바꾼다. 받을 수 없으면 어느 칸 때문인지 알린다. 글의 길이는 꾸러미를 쓸 때(core.package)와 같은 한계로 본다."""
    if not isinstance(card, dict):
        raise ValueError("기능의 소개가 아님")
    id, version, title, made_from = (card.get(name) for name in ("featureId", "version", "title", "madeFrom"))
    right = {
        "가전": card.get("appliances") == ["washer"],  # 돌려 볼 수 있는 것은 세탁기 하나에 쓰는 기능뿐이다
        "이름이나 버전": _named(id, version),
        "제목": _text(title, MAX_TITLE),
        "고객의 말": _text(made_from, MAX_MADE_FROM),
    }
    for name, ok in right.items():
        if not ok:
            raise _Wrong(f"기능 소개의 {name}이 없거나 잘못 적혀 있습니다")
    return Installed(id, version, title, made_from, digest)


def _scenes(scenes: list) -> list:
    """scenes.json의 장면을 하나씩 읽어 본다. 받을 수 없으면 몇 번째 장면이 왜 그런지 알린다."""
    for number, scene in enumerate(scenes, 1):
        try:
            _scene(scene)
        except BROKEN as error:
            raise _Wrong(f"{number}번째 장면이 잘못 적혀 있습니다{_why(error)}") from error
    return scenes


def _why(error: Exception) -> str:
    """장면을 읽는 쪽이 우리말로 적어 준 까닭(어느 칸이 어떻게 틀렸는지)을 덧붙인다.

    파이썬이 낸 영어 오류, 적을 수 없는 글, 끝없이 긴 글은 고객에게 보이지 않는다. 그때에도 까닭은 오류에 이어져 있다.
    """
    why = str(error)
    ours = type(error) is ValueError and _text(why, MAX_WHY) and re.search("[가-힣]", why)
    return f"({why})" if ours else ""


def _scene(scene: dict) -> None:
    """장면 하나. core.scenes가 읽을 수 있어야 하고, 돌려 보는 쪽이 믿는 대로 제목은 글, 시각은 정수, 기대하는 값은 수여야 한다.

    여기서 거르지 않으면 돌려 보다가 꾸러미 탓으로 죽는데, 그때 난 오류는 프로그램의 오류와 가릴 수 없다.
    """
    start, expect = read_scene(scene)
    clock = (start.hour, *(minute for minute, _ in start.events))
    values = [step[name] for step in expect.get("steps", ()) for name in step.keys() - {"do", "at"}]
    ends = [end for value in values for end in (value if isinstance(value, list) else [value])]
    numbers = all(isinstance(end, (int, float)) and abs(end) < 1e308 for end in ends)  # 이보다 큰 정수는 글로 바꾸다가 죽는다
    if not _text(scene.get("title")) or not all(isinstance(minute, int) for minute in clock) or not numbers:
        raise ValueError("제목이 글이 아니거나 수가 올 자리에 다른 것이 있음")


def _named(id: object, version: object) -> bool:
    """폴더 이름으로 써도 되는 이름과 버전인가. 꾸러미를 쓸 때(core.package)와 같은 규칙으로 보아 다른 곳을 가리키지 못하게 한다."""
    named = isinstance(id, str) and NAME.fullmatch(id) and not RESERVED.fullmatch(id) and len(id) <= 40
    return bool(named) and type(version) is int and 1 <= version <= MAX_VERSION  # True와 1.0은 버전이 아니다


def _text(text: object, most: int | None = None) -> bool:
    """setup.json에 적을 수 있는 글인가. 반쪽 글자가 섞인 글은 적다가 죽으므로 미리 걸러 낸다. most는 받아 주는 가장 긴 길이."""
    if not isinstance(text, str) or (most is not None and len(text) > most):
        return False
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _folder(home: Path, feature: Installed) -> Path:
    """기능이 놓이는 폴더. 이름과 버전이 폴더 이름이 되는 곳은 여기뿐이다. 지금의 이름 규칙에 맞지 않으면 어디도 가리키지 않고 거절한다."""
    if not _named(feature.id, feature.version):
        raise Refused(UNSAFE)
    return home / "features" / feature.id / f"v{feature.version}-{feature.digest[:8]}"


def _holds(folder: Path, digest: str) -> bool:
    """폴더에 든 세 파일이 그 지문과 같은가."""
    try:
        return _digest({name: (folder / name).read_bytes() for name in FILES}) == digest
    except OSError:
        return False


def _digest(files: dict[str, bytes]) -> str:
    whole = hashlib.sha256()
    for name in FILES:
        whole.update(hashlib.sha256(files[name]).digest())
    return whole.hexdigest()


def _flat(setup: Setup) -> dict:
    return {"number": setup.number, "features": setup.features, "before": setup.before, "why": setup.why}


def to_card(setup: Setup) -> dict:
    """묶음 하나를 기록부에 적는 모양(글과 수만 든 dict)으로 바꾼다. 누가 바꿨는지(by)는 기록부가 따로 적는다."""
    return {**_flat(setup), "features": [asdict(feature) for feature in setup.features]}


def from_card(card: dict, number: int) -> Setup:
    """기록부에 적힌 묶음 하나. 번호는 0부터 차례로 늘고, 되돌아갈 번호는 제 번호보다 앞이어야 한다. 아니면 ValueError 같은 것(BROKEN)이 난다."""
    if set(card) != {"number", "features", "before", "why"}:  # history는 Setup의 칸 이름이지만 파일에 적는 칸이 아니다
        raise ValueError("모르는 칸이 있거나 칸이 빠짐")
    setup = Setup(**{**card, "features": tuple(_stored(**feature) for feature in card["features"])})
    back = setup.before is None or (type(setup.before) is int and 0 <= setup.before < number)
    if type(setup.number) is not int or setup.number != number or not back or not _text(setup.why):
        raise ValueError("번호나 까닭이 잘못 적힘")
    return setup


def _stored(id: str, version: int, title: str, made_from: str, digest: str) -> Installed:
    """setup.json에 적혀 있던 기능의 이름표. 다시 적을 수 있는 글과 수인지만 본다.

    이름이 지금의 이름 규칙에 맞는지는 여기서 보지 않는다. 예전 규칙으로 넣은 기능 하나 때문에 기록 전체를 못 읽으면 되돌릴 길도 없다.
    그 이름은 폴더로 쓰는 자리(_folder)에서 그 기능 하나만 거절한다.
    """
    if type(version) is not int or not all(map(_text, (id, title, made_from, digest))):
        raise ValueError("글자나 수를 적을 칸에 다른 것이 있음")
    return Installed(id, version, title, made_from, digest)


def _write(home: Path, now: Setup, new: Setup, book, by: str) -> Setup:
    """새 묶음을 기록부에 적는다. 함께 쓰는 기록부가 그 사이 바뀌었다고 하면 적지 않고 Refused."""
    new = replace(new, by=by)
    if not book.swap(home, now, new, by):
        raise Refused(_moved(read_setup(home, book=book), now.number))
    return replace(new, history=(*now.history, new))


def _patiently(do: Callable, path: Path):
    """Windows에서는 누가 setup.json(path)을 읽는 동안 그 파일을 바꿔 끼우지 못하고, 바꿔 끼우는 동안에는 읽지 못한다.

    이 프로그램 안에서는 차례를 지켜 겹치지 않게 하고, 다른 프로그램이 읽는 것은 잠깐이므로 조금 쉬었다가 다시 해 본다.
    쉬는 동안에는 차례를 내놓아 다른 세탁기를 읽는 쪽이 기다리지 않게 한다. 끝내 안 되면 그 오류를 그대로 낸다.
    """
    for wait in WAITS:
        try:
            with _file:
                return do()
        except PermissionError:
            if path.is_dir():  # 그 자리에 폴더가 있으면 기다려도 풀리지 않는다
                raise
        time.sleep(wait)
    with _file:
        return do()
