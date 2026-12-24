"""세탁기를 쓴 기록(watch.events)을 PostgreSQL의 usage_events에 적고 읽는다.

요청의 기록(store.journal)처럼, 적지 못해도 세탁기는 그대로 돈다. 적지 못한 까닭은 trouble에 남는다.
읽는 쪽은 다르다. 기록을 읽지 못했는데 빈 기록으로 여기면 "고칠 것이 없다"고 잘못 말하게 되므로 Unread를 낸다.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

import psycopg

from store.installs import KEY, name_of
from store.journal import SCHEMA, URL, WAIT, _local
from watch.events import Event

REST = 30  # 이어지지 않으면 이만큼(초) 쉬었다가 다시 해 본다
ADD = "INSERT INTO usage_events (appliance, kind, feature, version, happened, run, detail) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)"
READ = "SELECT kind, happened, feature, version, run, detail FROM usage_events WHERE appliance = %s AND happened >= %s ORDER BY id"


class Unread(Exception):
    """사용 기록을 읽지 못했다."""


class Quiet:
    """적지 않는 사용 기록. 데이터베이스가 준비되지 않았을 때 쓴다."""

    trouble = ""

    def add(self, events: Sequence[Event]) -> bool:
        return False

    def read(self, since: datetime = datetime.min) -> list[Event]:
        return []


class Usage:
    def __init__(self, url: str, appliance: str = "washer", clock: Callable[[], float] = time.monotonic) -> None:
        self._url = url
        self.appliance = appliance
        self._clock = clock
        self._link: psycopg.Connection | None = None
        self._rest_until = 0.0
        self.trouble = ""  # 마지막으로 적지 못한 까닭. 적었으면 빈 글

    def add(self, events: Sequence[Event]) -> bool:
        """기록을 덧붙인다. 한 번에 넘긴 것은 모두 적히거나 하나도 적히지 않는다. 적지 못했으면 False."""
        rows = [
            (self.appliance, event.kind, event.feature, event.version, event.when, event.run, json.dumps(event.detail, ensure_ascii=False))
            for event in events
        ]
        if not rows or self._clock() < self._rest_until:
            return False
        try:
            link = self._linked()
            with link.transaction(), link.cursor() as cursor:
                cursor.executemany(ADD, rows)
        except (psycopg.Error, OSError) as error:
            self._drop()
            if not self.trouble:  # 이어지는 실패는 처음 한 번만 알린다
                print(f"사용 기록을 남기지 못했습니다: {error}", file=sys.stderr)
            self.trouble = str(error).strip() or type(error).__name__
            self._rest_until = self._clock() + REST
            return False
        self.trouble = ""
        return True

    def read(self, since: datetime = datetime.min) -> list[Event]:
        """이 가전의 기록을 적힌 순서대로 준다. since(세탁기의 달력)부터만. 읽지 못하면 Unread."""
        try:
            rows = self._linked().execute(READ, (self.appliance, since)).fetchall()
        except (psycopg.Error, OSError) as error:
            self._drop()
            raise Unread(str(error).strip() or type(error).__name__) from error
        return [Event(kind, when, feature, version, run, detail) for kind, when, feature, version, run, detail in rows]

    def close(self) -> None:
        self._drop()

    def _linked(self) -> psycopg.Connection:
        """이어 둔 연결. 없으면 잇고, 표가 아직 없으면 만든다. 다른 프로그램과 같은 순간에 만들다 부딪히지 않게 같은 잠금을 잡는다."""
        if self._link is None or self._link.closed:
            self._link = psycopg.connect(self._url, connect_timeout=WAIT, autocommit=True)
            if self._link.execute("SELECT to_regclass('usage_events')").fetchone()[0] is None:
                with self._link.transaction():
                    self._link.execute("SELECT pg_advisory_xact_lock(%s)", (KEY,))
                    self._link.execute(SCHEMA.read_text(encoding="utf-8"))
        return self._link

    def _drop(self) -> None:
        if self._link is not None:
            with contextlib.suppress(psycopg.Error, OSError):
                self._link.close()
            self._link = None


def connected(home: Path) -> Usage | Quiet:
    """이 컴퓨터에 준비된 데이터베이스의 사용 기록. 준비된 것이 없거나 꺼 두었으면(UP_DATABASE_URL=off) 적지 않는 기록을 준다."""
    url = os.environ.get(URL, "").strip() or _local()
    return Quiet() if not url or url.lower() == "off" else Usage(url, name_of(home))
