"""요청의 상태를 PostgreSQL에 적는다. 상태의 원본은 데이터베이스 한 곳이고(계획서 3절), n8n은 그 표를 보고 사람에게 알린다.

데이터베이스가 없거나 꺼져 있어도 화면은 그대로 돈다. 그때는 적지 못할 뿐이고, 까닭은 trouble에 남는다.
표의 모양은 schema.sql에 있다. 상태를 적으면 데이터베이스가 request_changes에 한 줄을 스스로 남긴다.
요청이 지나온 것(설계서, 쓴 코드, 장면별 시험 결과, 통과한 코드)도 여기서 적는다. 이 줄들은 덧붙이기만 한다.
연결은 한 번 이어서 계속 쓴다. 요청 하나에 열 번 넘게 적기 때문이다. 그사이 끊겼으면 한 번만 새로 잇는다.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import psycopg

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = Path(__file__).with_name("schema.sql")
URL = "UP_DATABASE_URL"  # 데이터베이스 주소를 직접 주는 환경 변수. 'off'면 적지 않는다(시험이 쓴다)
REST = 30  # 이어지지 않으면 이만큼(초) 쉬었다가 다시 해 본다. 꺼진 데이터베이스를 말 한마디마다 기다리지 않으려는 것이다
WAIT = 2  # 이을 때 기다리는 시간(초)
KNOWN = ("lane", "title", "why", "feature", "version")  # 상태와 함께 적을 수 있는 칸


SAID, USED = "고객의 말", "사용 기록"  # 요청이 온 곳. 뒤의 것은 쓰는 모습을 보고 에이전트가 먼저 꺼낸 것이다


class Silent:
    """적지 않는 기록. 데이터베이스를 잇지 않은 화면과 시험이 쓴다."""

    trouble = ""

    def open(self, text: str, source: str = SAID) -> str | None:
        return None

    def mark(self, request: str | None, status: str, **known) -> None:
        pass

    def fill(self, request: str | None, **known) -> None:
        pass

    def end(self, request: str | None, why: str) -> None:
        pass

    def back(self, feature: str, version: int) -> None:
        pass

    def spec(self, request: str | None, round: int, design: dict) -> None:
        pass

    def tested(self, request: str | None, attempt: int, scenes: list[dict]) -> None:
        pass

    def pack(self, request: str | None, feature: str, version: int, title: str, code: str, scenes: list[dict], improves: int | None = None) -> None:
        pass

    def wrote(self, request: str | None, attempt: int, code: str, problems: list[str]) -> None:
        pass

    def push(self, text: str, clock: str = "") -> None:
        pass


class Journal:
    def __init__(self, url: str, clock=time.monotonic) -> None:
        self._url = url
        self._clock = clock
        self._ready = False  # 표를 만들어 두었는가
        self._link: psycopg.Connection | None = None  # 이어 둔 연결
        self._rest_until = 0.0
        self.trouble = ""  # 마지막으로 적지 못한 까닭. 적었으면 빈 글

    def open(self, text: str, source: str = SAID) -> str | None:
        """새 요청을 '접수'로 적고 그 번호를 준다. 적지 못했으면 None. source는 요청이 온 곳(고객의 말, 사용 기록)이다."""
        request = str(uuid.uuid4())
        added = self._write("INSERT INTO requests (id, source, text, status) VALUES (%s, %s, %s, '접수')", (request, source, text))
        return request if added else None

    def mark(self, request: str | None, status: str, **known) -> None:
        """요청의 상태를 바꾼다. 함께 알게 된 것(제목, 꾸러미 …)도 같은 문장으로 적는다."""
        if request:
            sets, values = _sets(known)
            self._write(f"UPDATE requests SET status = %s, changed_at = now(){sets} WHERE id = %s", (status, *values, request))

    def fill(self, request: str | None, **known) -> None:
        """상태는 그대로 두고 알게 된 것만 채운다. 변화로 남지 않는다."""
        sets, values = _sets(known)
        if request and values:
            self._write(f"UPDATE requests SET changed_at = now(){sets} WHERE id = %s", (*values, request))

    def end(self, request: str | None, why: str) -> None:
        """설치까지 가지 않고 끝난 요청에 그 까닭을 적는다. 상태 이름은 바꾸지 않는다."""
        if request:
            self._write("UPDATE requests SET ended = %s, changed_at = now() WHERE id = %s AND ended = ''", (why, request))

    def back(self, feature: str, version: int) -> None:
        """세탁기에서 뺀 기능을 넣었던 요청을 '되돌림'으로 적는다."""
        self._write(
            "UPDATE requests SET status = '되돌림', changed_at = now() WHERE feature = %s AND version = %s AND status = '설치됨'",
            (feature, version),
        )

    def spec(self, request: str | None, round: int, design: dict) -> None:
        """AI가 쓴 설계서를 남긴다. round는 고객의 대답을 몇 번 들은 뒤에 쓴 것인가."""
        if request:
            self._write(
                "INSERT INTO specs (request, round, lane, title, said, assumed, asks, why, scenes)"
                " VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s::jsonb)",
                (
                    request,
                    round,
                    design.get("lane", ""),
                    design.get("title", ""),
                    *(_json(design.get(name, [])) for name in ("said", "assumed", "asks")),
                    design.get("why", ""),
                    _json(design.get("scenes", [])),
                ),
            )

    def tested(self, request: str | None, attempt: int, scenes: list[dict]) -> None:
        """코드를 한 번 써서 시험한 결과를 장면마다 한 줄씩 남긴다. scenes의 칸은 scene, passed, log."""
        if request and scenes:
            self._write(
                "INSERT INTO test_runs (request, attempt, scene, passed, log)"
                " SELECT %s, %s, run->>'scene', (run->>'passed')::boolean, run->'log' FROM jsonb_array_elements(%s::jsonb) AS run",
                (request, attempt, _json(scenes)),
            )

    def pack(
        self, request: str | None, feature: str, version: int, title: str, code: str, scenes: list[dict], improves: int | None = None
    ) -> None:
        """시험을 통과해 꾸러미로 저장한 코드를 남긴다. improves는 이 버전이 고친 앞 버전이다."""
        if request:
            self._write(
                "INSERT INTO features (request, feature, version, title, code, scenes, improves) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)",
                (request, feature, version, title, code, _json(scenes), improves),
            )

    def wrote(self, request: str | None, attempt: int, code: str, problems: list[str]) -> None:
        """쓴 코드를 남긴다. 검사나 시험에서 떨어진 코드도 남는다. problems가 비어 있으면 통과한 코드다."""
        if request:
            self._write(
                "INSERT INTO attempts (request, attempt, code, passed, problems) VALUES (%s, %s, %s, %s, %s::jsonb)",
                (request, attempt, code, not problems, _json(problems)),
            )

    def push(self, text: str, clock: str = "") -> None:
        """세탁기가 도는 중에 휴대폰으로 보낸 알림을 남긴다. n8n이 화면 밖의 사람에게도 알린다. clock은 그때 세탁기의 시계."""
        self._write("INSERT INTO notices (text, clock) VALUES (%s, %s)", (text, clock))

    def _write(self, sql: str, values: tuple) -> bool:
        if self._clock() < self._rest_until:
            return False
        try:
            kept = self._link is not None and not self._link.closed  # 앞서 이어 둔 연결로 적는가
            try:
                self._linked().execute(sql, values)
            except psycopg.OperationalError:
                self._drop()
                if not kept:
                    raise
                self._linked().execute(sql, values)  # 이어 둔 연결이 그사이 끊겼다(데이터베이스를 다시 켰다). 새로 이어 한 번만 다시 적는다
        except (psycopg.Error, OSError) as error:
            self._drop()
            if not self.trouble:  # 이어지는 실패는 처음 한 번만 알린다
                print(f"요청 기록을 남기지 못했습니다: {error}", file=sys.stderr)
            self.trouble = str(error).strip() or type(error).__name__
            self._rest_until = self._clock() + REST
            return False
        self.trouble = ""
        return True

    def _linked(self) -> psycopg.Connection:
        """이어 둔 연결. 없으면 잇고, 처음 이을 때 표를 만든다. 문장마다 바로 적히게(autocommit) 잇는다."""
        if self._link is None or self._link.closed:
            self._link = psycopg.connect(self._url, connect_timeout=WAIT, autocommit=True)
            if not self._ready:
                self._link.execute(SCHEMA.read_text(encoding="utf-8"))
                self._ready = True
        return self._link

    def shut(self) -> None:
        """이어 둔 연결을 닫는다. 다음에 적을 때 다시 잇는다."""
        self._drop()

    def _drop(self) -> None:
        if self._link is not None:
            with contextlib.suppress(psycopg.Error, OSError):
                self._link.close()
            self._link = None


def _sets(known: dict) -> tuple[str, list]:
    """UPDATE에 덧붙일 ', 칸 = %s …'와 그 값. 칸 이름은 KNOWN에 있는 것만 받는다."""
    unknown = [name for name in known if name not in KNOWN]
    if unknown:
        raise ValueError(f"요청 기록에 없는 칸입니다: {', '.join(unknown)}")
    return "".join(f", {name} = %s" for name in known), list(known.values())


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def connected() -> Journal | Silent:
    """이 컴퓨터에 준비된 데이터베이스로 가는 기록. 준비된 것이 없으면 적지 않는 기록을 준다."""
    url = os.environ.get(URL, "").strip() or _local()
    return Silent() if not url or url.lower() == "off" else Journal(url)


def _local() -> str:
    """compose.yaml이 띄운 데이터베이스의 주소. 비밀번호는 .env에 있다."""
    try:
        lines = (ROOT / ".env").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    values = {}
    for line in lines:
        name, equals, value = line.partition("=")
        if equals and not name.lstrip().startswith("#"):
            values[name.strip()] = value.strip()
    password = values.get("UP_DB_PASSWORD", "")
    if not password:
        return ""
    return f"postgresql://up:{quote(password, safe='')}@127.0.0.1:{values.get('UP_DB_PORT') or 5434}/up"
