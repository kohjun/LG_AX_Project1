"""AI 창구. AI를 부르는 곳은 ask(지시문, 물음) 하나다. 어느 회사의 AI를 쓰든 이 파일만 바꾼다.

    model = Exaone()                       LG AI연구원의 K-EXAONE. 키는 환경 변수 EXAONE_API_KEY에서만 읽는다
    text = model.ask(지시문, 물음)         AI가 쓴 글을 그대로 돌려준다

    Fake(["답 1", "답 2"])                 대역. 자동 시험이 키와 인터넷 없이 쓴다
    Cached(model, "evals/answers.json")    같은 지시문과 같은 물음에는 받아 둔 답을 다시 쓴다

잘못되었을 때는 어느 AI든 ModelError 하나로 알린다. code로 까닭을 가린다.
    no_key      키가 없거나 받아들여지지 않음
    offline     연결하지 못함
    slow        기다리는 시간을 넘김
    busy        요청이 몰림
    used_up     오늘 쓸 수 있는 횟수를 다 씀. 또는 이번에 쓰기로 한 횟수를 다 씀
    declined    AI가 요청을 받지 않음
    no_answer   쓸 수 있는 답이 오지 않음
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Protocol

NAME = "k-exaone"  # 2026년 12월 7일에 'K-EXAONE 2.5'가 이 이름 하나로 바뀌었다
URL = "https://api.exaone.ai/v1/chat/completions"
KEY = "EXAONE_API_KEY"
EFFORT = "EXAONE_EFFORT"  # 답하기 전에 얼마나 깊이 생각할지 바꾸는 환경 변수
EFFORTS = ("low", "high", "max")  # K-EXAONE이 받는 값
MAX_TOKENS = 8_000  # 생각하는 데 쓴 토큰도 여기서 센다
WAIT = 120.0  # 답을 기다리는 초. 로봇 앞의 손님은 이만큼 기다리지 않는다. 지금은 재 보려고 넉넉히 둔다
SHORT_WAIT = 5.0  # 요청이 몰렸다고 할 때 이보다 오래 기다리라고 하면 기다리지 않고 알린다

SAYS = {
    "no_key": f"K-EXAONE 키가 없거나 받아들여지지 않았습니다. 환경 변수 {KEY}를 설정한 뒤 다시 실행해 주세요.",
    "offline": "AI에 연결하지 못했습니다.",
    "slow": "AI가 기다리는 시간 안에 답하지 않았습니다.",
    "busy": "AI에 요청이 몰렸습니다.",
    "used_up": "AI를 쓸 수 있는 횟수를 다 썼습니다.",
    "declined": "AI가 요청을 받지 않았습니다.",
    "no_answer": "AI에게서 쓸 수 있는 답을 받지 못했습니다.",
}


class ModelError(Exception):
    def __init__(self, code: str, detail: str = ""):
        self.code = code
        super().__init__(SAYS[code] + (f" ({detail})" if detail else ""))


class Model(Protocol):
    name: str

    def ask(self, system: str, text: str) -> str: ...


def key() -> str:
    """이 컴퓨터에 설정된 K-EXAONE 키. 없거나 키로 쓸 수 없는 글이면 빈 글. 키는 어디에도 적거나 찍지 않는다."""
    value = os.environ.get(KEY, "").strip()
    return value if value.isascii() and value.isprintable() and " " not in value else ""


def _post(url: str, headers: dict, body: dict, wait: float) -> tuple[int, dict, bytes]:
    """요청 하나를 보내고 (상태, 머리말, 몸통)을 돌려준다. 시험에서는 이 자리를 가짜로 바꾼다."""
    request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=wait) as reply:
            return reply.status, {k.lower(): v for k, v in reply.headers.items()}, reply.read()
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}, error.read()


class Exaone:
    """K-EXAONE API(docs.exaone.ai). 약관은 비상업적 이용만 허용하고, 다른 사람이 입력하는 서비스에 붙이는 것을 막는다."""

    def __init__(
        self,
        name: str = NAME,
        *,
        effort: str = "",
        wait: float = WAIT,
        url: str = URL,
        post: Callable = _post,
        sleep: Callable[[float], None] = time.sleep,
    ):
        asked = os.environ.get(EFFORT, "").strip().lower()
        self.name = name
        # 화면은 빨리 떠야 하므로 가장 얕게 생각하게 한다. 환경 변수에 모르는 값이 있으면 요청마다 거절당하므로 low로 둔다
        self.effort = effort or (asked if asked in EFFORTS else "low")
        self.wait, self.url = wait, url
        self._post, self._sleep = post, sleep
        self.used = {"calls": 0, "read": 0, "wrote": 0, "thought": 0}  # 부른 횟수와 토큰
        self.left_today: int | None = None  # 오늘 더 부를 수 있는 횟수. 답의 머리말에 적혀 올 때만 안다
        self.last: dict = {}

    def ask(self, system: str, text: str) -> str:
        secret = key()
        if not secret:
            raise ModelError("no_key")
        body = {
            "model": self.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
            "max_tokens": MAX_TOKENS,
            "reasoning_effort": self.effort,
            "stream": False,
        }
        headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"}
        began = time.perf_counter()
        for last in (False, True):
            try:
                status, heads, raw = self._post(self.url, headers, body, self.wait)
            except (TimeoutError, socket.timeout) as error:
                raise ModelError("slow", f"{self.wait:.0f}초") from error
            except (urllib.error.URLError, OSError) as error:
                if isinstance(getattr(error, "reason", None), (TimeoutError, socket.timeout)):
                    raise ModelError("slow", f"{self.wait:.0f}초") from error
                raise ModelError("offline") from error
            self._count_left(heads)
            pause = _pause(heads)
            if status != 429 or last or pause is None:
                break
            self._sleep(pause)  # 초당, 분당 한도에 걸렸을 때만 잠깐 기다렸다가 한 번 더 보낸다
        if status == 401:
            raise ModelError("no_key")
        if status == 429:
            raise ModelError("used_up" if heads.get("x-day-rate-limit-remaining") == "0" else "busy")
        if status != 200:
            raise ModelError("declined", f"{status} {_description(raw)}".strip())
        try:
            data = json.loads(raw)
            choice, usage = data["choices"][0], data.get("usage") or {}
            done, content = choice["finish_reason"], choice["message"]["content"]
        except (ValueError, LookupError, TypeError, RecursionError) as error:
            raise ModelError("no_answer", "답을 읽지 못함") from error
        details = usage.get("completion_tokens_details")
        thought = usage.get("reasoning_tokens") or (details.get("reasoning_tokens") if isinstance(details, dict) else 0) or 0
        self.used["calls"] += 1
        self.used["read"] += usage.get("prompt_tokens") or 0
        self.used["wrote"] += usage.get("completion_tokens") or 0
        self.used["thought"] += thought
        self.last = {"sec": time.perf_counter() - began, "hit": False}
        if done != "stop" or not isinstance(content, str) or not content.strip():
            raise ModelError("no_answer", f"끝난 까닭 {done}")
        return content.strip()

    def _count_left(self, heads: dict) -> None:
        try:
            self.left_today = int(heads["x-day-rate-limit-remaining"])
        except (KeyError, ValueError):
            pass


def _pause(heads: dict) -> float | None:
    """요청이 몰렸다는 답이 얼마 뒤에 다시 오라고 하는가. 오늘 몫을 다 썼거나 오래 기다려야 하면 None."""
    if heads.get("x-day-rate-limit-remaining") == "0":
        return None
    try:
        seconds = float(heads["retry-after-ms"]) / 1000 if "retry-after-ms" in heads else float(heads.get("retry-after", 1))
    except ValueError:
        return None
    return seconds if 0 <= seconds <= SHORT_WAIT else None


def _description(raw: bytes) -> str:
    try:
        return str(json.loads(raw).get("description", ""))[:200]
    except (ValueError, AttributeError, RecursionError):
        return ""


class Fake:
    """대역. 적어 둔 답을 차례로 돌려준다. 답 자리에 함수를 두면 (지시문, 물음)을 받아 답을 만든다.

    답 자리에 ModelError를 두면 그 차례에 그 오류를 낸다. 답이 떨어지면 no_answer.
    """

    name = "fake"

    def __init__(self, answers: list | Callable[[str, str], str] | None = None, sec: float = 0.0):
        self.answers = answers if callable(answers) else list(answers or [])
        self.asked: list[tuple[str, str]] = []  # 받은 (지시문, 물음)
        self.sec = sec
        self.last: dict = {}

    def ask(self, system: str, text: str) -> str:
        self.asked.append((system, text))
        self.last = {"sec": self.sec, "hit": False}
        if callable(self.answers):
            return self.answers(system, text)
        if not self.answers:
            raise ModelError("no_answer", "대역에 적어 둔 답이 떨어짐")
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Cached:
    """같은 지시문과 같은 물음에는 받아 둔 답을 다시 쓴다.

    물음에는 그때의 주문과 화면 설정이, 지시문에는 메뉴판이 들어 있다. 그래서 셋 가운데 하나라도 다르면 새로 묻는다.
    path를 주면 파일에도 적어 둔다. 손님의 말이 그대로 남으므로 파일은 채점처럼 지어낸 말에만 쓴다.
    limit는 새로 부를 수 있는 횟수다. 넘으면 부르지 않고 used_up을 낸다. 하루 몫을 지키려고 둔다.
    """

    def __init__(self, model: Model, path: str | Path | None = None, limit: int | None = None):
        self.model, self.name = model, model.name
        self.path = Path(path) if path is not None else None
        self.limit = limit
        self.fresh, self.hits = 0, 0  # 새로 부른 횟수, 받아 둔 답을 쓴 횟수
        self.last: dict = {}
        self._answers: dict[str, dict] = {}
        if self.path is not None and self.path.exists():
            self._answers = json.loads(self.path.read_text(encoding="utf-8"))

    def ask(self, system: str, text: str) -> str:
        mark = hashlib.sha256("\x1f".join((self.model.name, system, text)).encode("utf-8")).hexdigest()
        kept = self._answers.get(mark)
        if kept is not None:
            self.hits += 1
            self.last = {"sec": kept["sec"], "hit": True}  # sec은 처음 받을 때 걸린 시간
            return kept["answer"]
        if self.limit is not None and self.fresh >= self.limit:
            raise ModelError("used_up", f"이번에 쓰기로 한 {self.limit}번")
        began = time.perf_counter()
        self.fresh += 1
        answer = self.model.ask(system, text)
        sec = getattr(self.model, "last", {}).get("sec", time.perf_counter() - began)
        self.last = {"sec": sec, "hit": False}
        self._answers[mark] = {"answer": answer, "sec": round(sec, 3), "text": text}
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._answers, ensure_ascii=False, indent=1), encoding="utf-8")
        return answer


def connected(**options) -> Model | None:
    """이 컴퓨터에서 바로 쓸 수 있는 AI. 요청을 보내지 않고 키가 있는지만 본다. 없으면 None. options는 Exaone에 넘긴다(wait 등)."""
    return Exaone(**options) if key() else None
