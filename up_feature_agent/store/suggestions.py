"""고객에게 꺼낸 제안의 장부. 무엇을 꺼냈고 고객이 어떻게 답했는지를 PostgreSQL의 suggestions에 적는다.

무엇을 꺼낼지는 watch.suggest가 이 장부를 보고 정한다(한 번에 하나, 거절하면 30일).
장부를 읽지 못했는데 빈 장부로 여기면 거절한 제안을 또 꺼내게 되므로, 읽지 못하면 Unread를 낸다. 적지 못해도 마찬가지로 Unread다.
적지 못한 제안을 고객에게 보여 주면 답을 적을 곳이 없다.
"""

from __future__ import annotations

import contextlib
import json
import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import psycopg

from store.installs import KEY, name_of
from store.journal import SCHEMA, URL, WAIT, _local
from store.usage import Unread
from watch.suggest import WAITING, Suggestion

COLUMNS = "id, key, kind, feature, version, raised, state, closed, new_version, words, ask, seen, request"
ADD = """INSERT INTO suggestions (appliance, key, kind, feature, version, raised, state, closed, new_version, words, ask, seen, request)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s) RETURNING id"""
READ = f"SELECT {COLUMNS} FROM suggestions WHERE appliance = %s ORDER BY id"
CLOSE = "UPDATE suggestions SET state = %s, closed = %s, new_version = COALESCE(%s, new_version) WHERE appliance = %s AND id = %s AND state = '기다림'"


class Taken(Exception):
    """이미 고객의 답을 기다리는 제안이 있다. 한 번에 하나만 꺼낸다."""


class Kept:
    """프로그램 안에만 두는 장부. 데이터베이스가 준비되지 않았을 때와 가상 고객을 채점할 때 쓴다."""

    def __init__(self) -> None:
        self._all: list[Suggestion] = []

    def read(self) -> list[Suggestion]:
        return list(self._all)

    def add(self, suggestion: Suggestion) -> Suggestion:
        if suggestion.state == WAITING and any(one.state == WAITING for one in self._all):
            raise Taken
        self._all.append(replace(suggestion, id=len(self._all) + 1))
        return self._all[-1]

    def close(self, id: int, state: str, when: datetime, new: int | None = None) -> bool:
        """기다리던 제안을 닫는다. 그런 제안이 없으면 False. new는 대답을 듣고 그 자리에서 만든 고친 버전이다."""
        for index, one in enumerate(self._all):
            if one.id == id and one.state == WAITING:
                self._all[index] = replace(one, state=state, closed=when, new=one.new if new is None else new)
                return True
        return False


class Book:
    def __init__(self, url: str, appliance: str = "washer") -> None:
        self._url = url
        self.appliance = appliance
        self._link: psycopg.Connection | None = None

    def read(self) -> list[Suggestion]:
        """이 가전에 꺼낸 제안 모두, 꺼낸 순서대로."""
        rows = self._run(lambda link: link.execute(READ, (self.appliance,)).fetchall())
        return [
            Suggestion(
                key, kind, feature, version, raised, state, closed, new, words, ask, tuple(datetime.fromisoformat(when) for when in seen), id, request and str(request)
            )
            for id, key, kind, feature, version, raised, state, closed, new, words, ask, seen, request in rows
        ]

    def add(self, suggestion: Suggestion) -> Suggestion:
        """제안을 적고 번호를 붙여 돌려준다. 기다리는 제안이 이미 있으면 Taken."""
        one = suggestion
        seen = json.dumps([when.isoformat() for when in one.seen])
        row = (self.appliance, one.key, one.kind, one.feature, one.version, one.raised, one.state, one.closed, one.new, one.words)
        try:
            id = self._run(lambda link: link.execute(ADD, (*row, json.dumps(one.ask, ensure_ascii=False), seen, one.request)).fetchone()[0])
        except Unread as error:
            if isinstance(error.__cause__, psycopg.errors.UniqueViolation):
                raise Taken from error
            raise
        return replace(one, id=id)

    def close(self, id: int, state: str, when: datetime, new: int | None = None) -> bool:
        return self._run(lambda link: link.execute(CLOSE, (state, when, new, self.appliance, id)).rowcount) == 1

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
            if self._link.execute("SELECT to_regclass('suggestions')").fetchone()[0] is None:
                self._make()
            elif self._link.execute("SELECT 1 FROM information_schema.columns WHERE table_name = 'suggestions' AND column_name = 'request'").fetchone() is None:
                self._make()  # 요청 번호 칸이 생기기 전에 만든 표
        return self._link

    def _make(self) -> None:
        with self._link.transaction():
            self._link.execute("SELECT pg_advisory_xact_lock(%s)", (KEY,))
            self._link.execute(SCHEMA.read_text(encoding="utf-8"))

    def _drop(self) -> None:
        if self._link is not None:
            with contextlib.suppress(psycopg.Error, OSError):
                self._link.close()
            self._link = None


def connected(home: Path) -> Book | Kept:
    """이 컴퓨터에 준비된 데이터베이스의 제안 장부. 준비된 것이 없거나 꺼 두었으면(UP_DATABASE_URL=off) 프로그램 안에만 두는 장부를 준다."""
    url = os.environ.get(URL, "").strip() or _local()
    return Kept() if not url or url.lower() == "off" else Book(url, name_of(home))
