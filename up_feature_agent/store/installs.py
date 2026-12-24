"""함께 쓰는 설치 기록부. 세탁기에 지금 켜진 기능 묶음과, 누가 언제 켜고 되돌렸는지를 PostgreSQL에 적는다.

core.setup의 install()과 rollback()에 book으로 넘겨 쓴다. 가족 여럿이 저마다의 화면(다른 프로그램, 다른 컴퓨터)으로
같은 세탁기를 바꿔도 한 번에 한 사람만 들어간다. 고객이 본 번호가 지금 번호와 같은지 확인하는 일과 새 묶음을 저장하는 일을
SQL 한 문장으로 하기 때문이다(SWAP). 읽고 나서 따로 쓰면 그 사이에 다른 사람이 끼어들어, 둘 다 "켜졌다"고 듣고 한 사람의 기능은 사라진다.

요청의 기록(store.journal)은 적지 못해도 집이 그대로 돌지만, 이 기록부는 그렇지 않다. 세탁기에 무엇이 켜져 있는지가 여기 있다.
그래서 데이터베이스가 이어지지 않으면 파일로 돌아가지 않고 거절한다(Refused). 두 곳에 따로 적히면 어느 쪽이 맞는지 알 수 없게 된다.
그동안에도 기본 코스는 돌릴 수 있다. 기능 파일은 전처럼 세탁기 폴더에 있고, 여기에는 무엇이 켜져 있는지만 적는다.

    uv run -m store.installs      # 이 컴퓨터의 세탁기에 지금 켜진 것과 바뀐 내력을 보여 준다
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import psycopg

from core.setup import BROKEN, ON_DISK, UNREAD, Refused, Setup, from_card, to_card
from store.journal import ROOT, SCHEMA, URL, WAIT, _local

REST = 5  # 이어지지 않으면 이만큼(초)은 곧바로 거절한다. 화면을 그릴 때마다 꺼진 데이터베이스를 기다리지 않으려는 것이다
UNSAVED = "세탁기의 기록에 적지 못했습니다. 잠시 뒤에 지금 모습을 보고 다시 해 주세요."
KEY = 20261224  # 표를 만드는 동안 잡는 잠금의 번호. 두 프로그램이 같은 순간에 표를 만들다가 부딪히지 않게 한다

READ = """
SELECT i.setup_version, i.features, i.before, i.why, i.approved_by, a.setup_version
  FROM appliances a JOIN installs i ON i.appliance = a.id
 WHERE a.id = %s
 ORDER BY i.setup_version
"""

# 처음 쓰는 가전의 줄을 만든다. 이미 있으면 아무것도 하지 않는다
FIRST = """
WITH made AS (INSERT INTO appliances (id) VALUES (%(appliance)s) ON CONFLICT (id) DO NOTHING RETURNING id)
INSERT INTO installs (appliance, setup_version, features, why) SELECT id, 0, '[]'::jsonb, '처음' FROM made
"""

# 확인과 저장을 한 문장으로. 고객이 본 번호(seen)가 지금 번호와 같을 때만 묶음을 바꾸고 그 일을 적는다.
# 돌아온 줄이 없으면 그 사이 다른 사람이 바꾼 것이고, 아무것도 적히지 않았다.
SWAP = """
WITH moved AS (
    UPDATE appliances
       SET setup_version = setup_version + 1, active_setup = %(features)s::jsonb, changed_at = now()
     WHERE id = %(appliance)s AND setup_version = %(seen)s
 RETURNING setup_version
)
INSERT INTO installs (appliance, setup_version, features, before, why, approved_by)
SELECT %(appliance)s, setup_version, %(features)s::jsonb, %(before)s, %(why)s, %(by)s FROM moved
RETURNING setup_version
"""

ADOPT = """
INSERT INTO appliances (id, setup_version, active_setup) VALUES (%(appliance)s, %(seen)s, %(features)s::jsonb)
ON CONFLICT (id) DO NOTHING RETURNING id
"""
ADOPTED = """
INSERT INTO installs (appliance, setup_version, features, before, why)
VALUES (%(appliance)s, %(seen)s, %(features)s::jsonb, %(before)s, %(why)s)
"""


class Installs:
    """가전 하나의 설치 기록부. core.setup.OnDisk와 같은 모양이다(history, swap)."""

    shared = True  # 다른 프로그램과 함께 쓴다. 차례는 프로그램 안의 잠금이 아니라 데이터베이스가 가린다

    def __init__(self, url: str, appliance: str = "washer", clock: Callable[[], float] = time.monotonic) -> None:
        self.appliance = appliance
        self.trouble = ""  # 마지막으로 읽거나 적지 못한 까닭. 됐으면 빈 글
        self._url = url
        self._clock = clock
        self._link: psycopg.Connection | None = None
        self._rest_until = 0.0

    def history(self, home: Path) -> tuple[Setup, ...]:
        """처음부터 지금까지의 묶음. 데이터베이스에 이 가전의 기록이 아직 없으면, 폴더의 파일에 적혀 있던 기록을 먼저 옮겨 온다."""
        rows = self._ask(READ, (self.appliance,), UNREAD)
        if not rows and self._adopt(home):
            rows = self._ask(READ, (self.appliance,), UNREAD)
        if not rows:
            return (Setup(),)
        try:
            cards = [({"number": number, "features": features, "before": before, "why": why}, by) for number, features, before, why, by, _ in rows]
            history = tuple(replace(from_card(card, number), by=by) for number, (card, by) in enumerate(cards))
            if history[-1].number != rows[-1][5]:
                raise ValueError("가전의 번호와 마지막 기록의 번호가 다름")
        except BROKEN as error:
            raise Refused(UNREAD) from error
        return history

    def swap(self, home: Path, now: Setup, new: Setup, by: str = "") -> bool:
        """지금 번호가 now의 번호와 같을 때만 new로 바꾸고 True. 그 사이 다른 사람이 바꿨으면 아무것도 적지 않고 False."""
        values = _values(self.appliance, now.number, new, by)
        if now.number == 0:
            self._ask(FIRST, values, UNSAVED)
        return bool(self._ask(SWAP, values, UNSAVED))

    def close(self) -> None:
        self._drop()

    def _adopt(self, home: Path) -> bool:
        """폴더의 setup.json에 적힌 기록을 통째로 옮긴다. 옮길 것이 있었으면 True(그 사이 다른 프로그램이 먼저 옮겼어도 True).

        파일이 망가져 있으면 Refused가 그대로 올라간다. 빈 세탁기로 시작하면 넣어 둔 기능을 잊게 된다.
        파일은 지우지 않는다. 옮긴 뒤로는 데이터베이스가 맞는 기록이고, 파일은 옮기던 날의 모습으로 남는다.
        """
        history = ON_DISK.history(home)
        if len(history) < 2:
            return False

        def move(link: psycopg.Connection) -> None:
            with link.transaction():  # 가전의 줄과 지난 기록이 함께 들어가거나 함께 안 들어간다
                last = _values(self.appliance, history[-1].number, history[-1], "")
                if link.execute(ADOPT, last).fetchone():
                    for old in history:
                        link.execute(ADOPTED, _values(self.appliance, old.number, old, ""))

        self._do(move, UNREAD)
        return True

    def _ask(self, sql: str, values: object, sorry: str) -> list:
        def ask(link: psycopg.Connection) -> list:
            cursor = link.execute(sql, values)
            return cursor.fetchall() if cursor.description else []

        return self._do(ask, sorry)

    def _do(self, work: Callable, sorry: str):
        """이어 둔 연결로 일을 한다. 되지 않으면 고객에게 할 말(sorry)로 거절하고, 잠깐은 다시 잇지 않는다.

        끊긴 연결은 새로 이어 한 번만 다시 해 본다. 번호를 확인하고 바꾸는 문장이라, 두 번 가도 두 번 바뀌지 않는다.
        """
        if self._clock() < self._rest_until:
            raise Refused(sorry)
        try:
            kept = self._link is not None and not self._link.closed
            try:
                done = work(self._linked())
            except psycopg.OperationalError:
                self._drop()
                if not kept:
                    raise
                done = work(self._linked())
        except (psycopg.Error, OSError) as error:
            self._drop()
            self.trouble = str(error).strip() or type(error).__name__
            self._rest_until = self._clock() + REST
            raise Refused(sorry) from error
        self.trouble = ""
        return done

    def _linked(self) -> psycopg.Connection:
        """이어 둔 연결. 없으면 잇고, 표가 아직 없으면 만든다. 문장마다 바로 적히게(autocommit) 잇는다."""
        if self._link is None or self._link.closed:
            self._link = psycopg.connect(self._url, connect_timeout=WAIT, autocommit=True)
            if self._link.execute("SELECT to_regclass('installs')").fetchone()[0] is None:
                with self._link.transaction():
                    self._link.execute("SELECT pg_advisory_xact_lock(%s)", (KEY,))
                    self._link.execute(SCHEMA.read_text(encoding="utf-8"))
        return self._link

    def _drop(self) -> None:
        if self._link is not None:
            with contextlib.suppress(psycopg.Error, OSError):
                self._link.close()
            self._link = None


def _values(appliance: str, seen: int, setup: Setup, by: str) -> dict:
    features = json.dumps(to_card(setup)["features"], ensure_ascii=False)
    return {"appliance": appliance, "seen": seen, "features": features, "before": setup.before, "why": setup.why, "by": by}


def name_of(home: Path) -> str:
    """세탁기 폴더가 데이터베이스에서 쓰는 이름. 이 프로젝트의 기본 폴더는 'washer'이고, 다른 폴더는 경로의 지문을 붙인다.

    폴더가 다르면 다른 세탁기다. 시험 삼아 만든 폴더가 기본 세탁기의 기록을 읽거나 바꾸지 않게 한다.
    """
    home = home.resolve()
    if home == (ROOT / "home" / "washer").resolve():
        return "washer"
    return f"{home.name[:20]}-{hashlib.sha256(str(home).encode('utf-8')).hexdigest()[:10]}"


def connected(home: Path) -> Installs | None:
    """이 컴퓨터에 준비된 데이터베이스의 설치 기록부. 준비된 것이 없거나 꺼 두었으면(UP_DATABASE_URL=off) None이고, 그때는 폴더의 파일에 적는다."""
    url = os.environ.get(URL, "").strip() or _local()
    return None if not url or url.lower() == "off" else Installs(url, name_of(home))


def main() -> None:
    home = Path(os.environ.get("UP_HOME") or ROOT / "home") / "washer"
    book = connected(home)
    if book is None:
        print("데이터베이스가 준비되지 않았습니다. 설치 기록은 폴더의 setup.json에 적힙니다.")
        history = ON_DISK.history(home)
    else:
        history = book.history(home)
        print(f"가전 '{book.appliance}' (PostgreSQL)")
    now = history[-1]
    names = ", ".join(f"{feature.title} v{feature.version}" for feature in now.features) or "없음"
    print(f"지금 묶음 {now.number}번, 켜진 기능: {names}")
    for old in history[-10:]:
        print(f"  {old.number:>3}  {old.why}{f'  ({old.by})' if old.by else ''}")


if __name__ == "__main__":
    try:
        main()
    except Refused as error:
        raise SystemExit(str(error)) from error
