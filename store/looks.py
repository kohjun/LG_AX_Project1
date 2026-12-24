"""쓴 기록을 살펴보라는 부름. n8n이 가전마다 하루에 한 줄을 looks에 넣고, 일꾼(maker.daily)이 그 줄을 가져가 살펴본 뒤 결과를 적는다.

n8n과 Python은 이 표에서만 만난다. n8n은 부르기만 하고 Python을 모르며, 일꾼은 누가 불렀는지 몰라도 된다.
일꾼이 꺼져 있던 날의 부름은 지워지지 않고 켜질 때까지 기다린다. 아직 가져가지 않은 부름은 가전마다 하나뿐이라 쌓이지도 않는다.
"""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg

from store.installs import KEY, name_of
from store.journal import SCHEMA, URL, WAIT, _local
from store.usage import Unread

ASK = "INSERT INTO looks (appliance, asked_by) VALUES (%s, %s) ON CONFLICT DO NOTHING RETURNING id"
# 가져가다 만 채로 한 시간이 지난 부름은 실패로 닫는다. 일꾼이 살펴보는 도중에 꺼진 것이다
LOST = """UPDATE looks SET ended_at = now(), outcome = '실패', note = '살펴보다가 멈춤'
 WHERE appliance = %s AND ended_at IS NULL AND started_at < now() - interval '1 hour'"""
# 두 일꾼이 같은 때에 가져가려 해도 한쪽만 받는다(줄을 잠그고, 잠긴 줄은 건너뛴다)
TAKE = """UPDATE looks SET started_at = now()
 WHERE id = (SELECT id FROM looks WHERE appliance = %s AND started_at IS NULL ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED)
RETURNING id, asked_by, asked_at, started_at, ended_at, outcome, note"""
DONE = "UPDATE looks SET ended_at = now(), outcome = %s, note = %s WHERE appliance = %s AND id = %s AND started_at IS NOT NULL AND ended_at IS NULL"
READ = "SELECT id, asked_by, asked_at, started_at, ended_at, outcome, note FROM looks WHERE appliance = %s ORDER BY id DESC LIMIT %s"


@dataclass(frozen=True)
class Call:
    """살펴보라는 부름 하나."""

    id: int
    by: str  # 누가 불렀나. n8n이 부른 것은 'n8n'
    asked: datetime
    started: datetime | None = None  # 일꾼이 가져간 때
    ended: datetime | None = None
    outcome: str = ""  # 살펴본 결과. 아직이면 빈 글
    note: str = ""


class Calls:
    def __init__(self, url: str, appliance: str = "washer") -> None:
        self._url = url
        self.appliance = appliance
        self._link: psycopg.Connection | None = None

    def ask(self, by: str = "손으로") -> bool:
        """이 가전을 살펴보라고 부른다. 아직 아무도 가져가지 않은 부름이 있으면 새로 넣지 않고 False."""
        return self._run(lambda link: link.execute(ASK, (self.appliance, by)).fetchone()) is not None

    def take(self) -> Call | None:
        """기다리는 부름을 가져간다. 없으면 None. 가져간 부름은 done으로 닫아야 한다."""

        def do(link: psycopg.Connection):
            link.execute(LOST, (self.appliance,))
            return link.execute(TAKE, (self.appliance,)).fetchone()

        row = self._run(do)
        return Call(*row) if row else None

    def done(self, id: int, outcome: str, note: str = "") -> bool:
        """가져간 부름에 살펴본 결과를 적는다. 그런 부름이 없거나 이미 닫혔으면 False."""
        return self._run(lambda link: link.execute(DONE, (outcome, note[:500], self.appliance, id)).rowcount) == 1

    def read(self, most: int = 10) -> list[Call]:
        """이 가전의 부름을 새것부터."""
        return [Call(*row) for row in self._run(lambda link: link.execute(READ, (self.appliance, most)).fetchall())]

    def shut(self) -> None:
        self._drop()

    def _run(self, do):
        try:
            return do(self._linked())
        except (psycopg.Error, OSError) as error:
            self._drop()
            raise Unread(str(error).strip() or type(error).__name__) from error

    def _linked(self) -> psycopg.Connection:
        """이어 둔 연결. 없으면 잇고, 표가 아직 없으면 만든다. 다른 프로그램과 같은 순간에 만들다 부딪히지 않게 같은 잠금을 잡는다."""
        if self._link is None or self._link.closed:
            self._link = psycopg.connect(self._url, connect_timeout=WAIT, autocommit=True)
            if self._link.execute("SELECT to_regclass('looks')").fetchone()[0] is None:
                with self._link.transaction():
                    self._link.execute("SELECT pg_advisory_xact_lock(%s)", (KEY,))
                    self._link.execute(SCHEMA.read_text(encoding="utf-8"))
        return self._link

    def _drop(self) -> None:
        if self._link is not None:
            with contextlib.suppress(psycopg.Error, OSError):
                self._link.close()
            self._link = None


def connected(home: Path) -> Calls | None:
    """이 컴퓨터에 준비된 데이터베이스의 부름. 준비된 것이 없거나 꺼 두었으면(UP_DATABASE_URL=off) None이다. 부름은 데이터베이스에만 있다."""
    url = os.environ.get(URL, "").strip() or _local()
    return None if not url or url.lower() == "off" else Calls(url, name_of(home))
