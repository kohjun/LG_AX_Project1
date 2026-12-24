"""AI 부르기. 기본은 LG AI연구원의 K-EXAONE이고, Claude로 바꿔 쓸 수 있다.

다른 회사의 AI를 더할 때는 ask() 하나만 있는 클래스를 새로 쓰면 된다.
잘못되었을 때는 어느 AI든 여기 있는 다섯 가지(NoAnswer, SignInNeeded, Busy, Offline, Declined)로만 알린다.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Callable
from typing import Protocol, TypeVar, get_args

import anthropic
import requests
from pydantic import ValidationError

from maker.shapes import Shape, Step

Answer = TypeVar("Answer", bound=Shape)
KINDS = {kind.__name__: get_args(kind.model_fields["do"].annotation)[0] for kind in get_args(Step)}  # 단계의 갈래와 그 do. Wash는 wash
OBJECT = re.compile(r'\{\s*"')  # JSON 객체는 이렇게 시작한다. 앞말의 {만들기} 같은 중괄호와 가리는 데 쓴다
MOST = 8  # 돌려주는 '어디가 틀렸는지'는 여덟 줄까지

DEFAULT = "k-exaone"  # 2026년 12월 7일에 'K-EXAONE 2.5'가 이 이름 하나로 바뀌었다
CLAUDE = "claude-opus-5-6"
MAX_TOKENS = 16_000

EXAONE_URL = "https://api.exaone.ai/v1/chat/completions"
EXAONE_KEY = "EXAONE_API_KEY"
EXAONE_MAX_TOKENS = 32_000  # K-EXAONE은 생각하는 데 쓴 토큰도 여기서 센다
EXAONE_WAIT = (10, 600)  # 연결과 답을 기다리는 초. 답하기 전에 늘 생각을 하므로 넉넉히 둔다
SHORT_WAIT = 10.0  # 요청이 몰렸다고 할 때 이보다 오래 기다리라고 하면 기다리지 않고 알린다
CHOSEN = "UP_MODEL"  # 화면이 쓸 AI를 바꾸는 환경 변수
EXAONE_EFFORT = "EXAONE_EFFORT"  # K-EXAONE이 답하기 전에 얼마나 깊이 생각할지 바꾸는 환경 변수
EFFORT = "low"  # 따로 정하지 않았을 때의 세기. 채점한 세기와 화면이 쓰는 세기를 같게 둔다(2026-12-24)
EFFORTS = ("low", "high", "max")  # K-EXAONE이 받는 값. medium과 minimal은 400으로 거절한다(2026-12-23에 보내 봄)

FORMAT = (
    "답은 아래 JSON Schema에 맞는 JSON 객체 하나만 적는다. 앞뒤에 설명이나 ``` 울타리를 붙이지 않는다.\n"
    "required에 있는 칸은 하나도 빠뜨리지 않고, Schema에 없는 칸은 만들지 않는다.\n"
    'null은 Schema에 "type": "null"이 있는 칸에만 적는다. 그런 칸이 아닌데 값이 없으면 목록은 [], 글은 ""(빈 글)로 둔다.\n'
)
AGAIN = "방금 답은 약속한 모양과 달라서 쓸 수 없다.\n{problems}\n같은 내용을 모양에 맞는 JSON 객체 하나로만 다시 적는다."
ONE_OF = (  # do가 틀린 단계에 돌려주는 말. 어느 갈래인지 알 수 없어 다른 칸은 짚지 못하므로, 한 번에 고치도록 칸 이야기를 함께 한다
    f"{', '.join(KINDS.values())} 가운데 하나여야 함. "
    f"일마다 적을 칸이 다르니 Schema의 {', '.join(KINDS)} 가운데 고른 일의 required에 있는 칸만 모두 적을 것"
)
UNFIT = "AI의 답이 약속한 모양과 다릅니다."  # 다시 받은 답도 모양이 틀렸을 때 사람이 읽는 글의 첫 줄

CLAUDE_SIGN_IN = (  # 라이브러리는 환경 변수의 키를 로그인보다 먼저 쓴다. 그 키가 거절당하면 다시 로그인해도 소용없다
    "Claude API 로그인이나 키가 없거나 받아들여지지 않았습니다. ANTHROPIC_API_KEY나 ANTHROPIC_AUTH_TOKEN이 설정되어 있으면 "
    "로그인보다 먼저 쓰이니 그 값을 바꾸거나 지우고, 없으면 문서/개발_안내.md의 'AI 연결하기'를 보고 로그인하거나 "
    "ANTHROPIC_API_KEY를 설정한 뒤 다시 실행해 주세요."
)
EXAONE_SIGN_IN = (
    f"K-EXAONE API 키가 없거나 받아들여지지 않았습니다. 문서/개발_안내.md의 'AI 연결하기'를 보고 {EXAONE_KEY}를 "
    "이 컴퓨터에 설정한 뒤 다시 실행해 주세요. 키는 받은 지 30일이 지나면 꺼집니다."
)


class NoAnswer(Exception):
    """AI에게서 쓸 수 있는 답을 받지 못했다."""


class SignInNeeded(Exception):
    """AI에 로그인하지 않았거나 키가 받아들여지지 않았다."""

    def __init__(self, text: str = CLAUDE_SIGN_IN) -> None:
        super().__init__(text)


class Busy(Exception):
    """AI에 요청이 몰렸거나 쓸 수 있는 횟수를 넘었다."""

    def __init__(self, today: bool = False) -> None:
        self.today = today  # 오늘 쓸 수 있는 횟수를 다 썼는가
        super().__init__("AI를 오늘 쓸 수 있는 횟수를 다 썼습니다. 내일 다시 해 주세요." if today else "AI에 요청이 너무 많이 몰렸습니다. 잠시 뒤에 다시 해 주세요.")


class Offline(Exception):
    """AI에 연결하지 못했다."""

    def __init__(self) -> None:
        super().__init__("AI에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.")


class Declined(Exception):
    """AI가 요청을 받지 않았다."""

    def __init__(self, status: int, why: str = "") -> None:
        self.status = status
        super().__init__(f"AI가 요청을 받지 않았습니다({status}){f': {why}' if why else ''}")


class Model(Protocol):
    name: str

    def ask(self, system: str, text: str, shape: type[Answer]) -> Answer: ...


class Exaone:
    """K-EXAONE API(docs.exaone.ai). 키는 환경 변수 EXAONE_API_KEY에서만 읽고 어디에도 적지 않는다.

    문서에 답의 모양을 강제하는 요청 방법이 나와 있지 않아, 지시문에 JSON Schema를 붙이고 받은 답을 직접 확인한다.
    """

    together = 1  # 채점할 때도 한 문제씩 묻는다. 초 단위 한도가 있고, 하루 몫을 거절당하는 데 쓰면 아깝다

    def __init__(self, name: str = DEFAULT, effort: str = "", url: str = EXAONE_URL, wait: Callable[[float], None] = time.sleep) -> None:
        self.name = name
        self.tokens = {"읽음": 0, "씀": 0, "그중 생각": 0}
        asked = os.environ.get(EXAONE_EFFORT, "").strip().lower()
        # 문서는 코드처럼 어려운 일에 high를 권하지만, 재 보니 low로도 같은 결과가 절반의 시간에 나왔고 점수도 low로 쟀다.
        # 환경 변수에 모르는 값이 적혀 있으면 요청마다 거절당하므로 기본값으로 둔다
        self._effort = effort or (asked if asked in EFFORTS else EFFORT)
        self._url = url
        self._wait = wait
        self._lock = threading.Lock()

    def ask(self, system: str, text: str, shape: type[Answer]) -> Answer:
        schema = json.dumps(shape.model_json_schema(), ensure_ascii=False)
        messages = [{"role": "system", "content": f"{system}\n\n{FORMAT}{schema}"}, {"role": "user", "content": text}]
        for last in (False, True):
            reply = self._send(messages)
            try:
                return shape.model_validate_json(_json_part(reply, shape))
            except ValidationError as error:  # 모양이 깨진 답은 어디가 틀렸는지 알려 주고 한 번만 다시 부탁한다
                if last:
                    raise _unfit(error) from error
                messages += [{"role": "assistant", "content": reply}, {"role": "user", "content": AGAIN.format(problems=_problems(error))}]
        raise AssertionError

    def _send(self, messages: list[dict]) -> str:
        key = exaone_key()
        if not key:
            raise SignInNeeded(EXAONE_SIGN_IN)
        body = {"model": self.name, "messages": messages, "max_tokens": EXAONE_MAX_TOKENS, "reasoning_effort": self._effort, "stream": False}
        for last in (False, False, True):
            try:
                reply = requests.post(self._url, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=EXAONE_WAIT)
            except requests.RequestException as error:
                raise Offline from error
            pause = _pause(reply)
            if reply.status_code != 429 or last or pause is None:
                break
            self._wait(pause)  # 초당, 분당 한도에 걸렸을 때만 잠깐 기다렸다가 다시 보낸다
        if reply.status_code == 401:
            raise SignInNeeded(EXAONE_SIGN_IN)
        if reply.status_code == 429:
            raise Busy(today=reply.headers.get("x-day-rate-limit-remaining") == "0")
        if reply.status_code != 200:
            raise Declined(reply.status_code, _description(reply))
        try:
            data = reply.json()
            choice, usage = data["choices"][0], data.get("usage") or {}
            done, content = choice["finish_reason"], choice["message"]["content"]
        except (ValueError, LookupError, TypeError, RecursionError) as error:  # 너무 깊이 겹친 글도 읽지 못한 답이다
            raise NoAnswer("AI의 답을 읽지 못함") from error
        with self._lock:  # 채점할 때는 여러 문제를 함께 묻는다
            self.tokens["읽음"] += usage.get("prompt_tokens") or 0
            self.tokens["씀"] += usage.get("completion_tokens") or 0
            details = usage.get("completion_tokens_details")  # 실제 응답은 생각한 토큰을 이 안에 적어 보낸다(2026-12-23에 받아 봄)
            inside = details.get("reasoning_tokens") if isinstance(details, dict) else None
            self.tokens["그중 생각"] += usage.get("reasoning_tokens") or inside or 0
        if done != "stop" or not isinstance(content, str) or not content.strip():
            raise NoAnswer(f"AI의 답이 끝까지 오지 않음: {done}")
        return content.strip()


def exaone_key() -> str:
    """이 컴퓨터에 설정된 K-EXAONE 키. 없거나 키로 쓸 수 없는 글이면 빈 글."""
    key = os.environ.get(EXAONE_KEY, "").strip()
    return key if key.isascii() and key.isprintable() and " " not in key else ""


def _json_part(text: str, shape: type[Shape]) -> str:
    """답에서 JSON만 꺼낸다. 앞뒤에 줄바꿈이나 ``` 울타리, 한두 마디 말이 붙어 올 수 있다.

    앞말이나 먼저 보인 코드에도 중괄호가 있을 수 있어, '{'마다 읽어 보고 모양에 맞는 첫 객체를 고른다.
    맞는 것이 없으면 답이었을 조각을 돌려줘, 그것이 어디가 틀렸는지 알리게 한다. 다른 조각의 안쪽이 아닌 조각 가운데 가장 긴 것이다.
    답은 객체 하나만 적게 했으므로 앞뒷말의 작은 객체보다 보통 길고, 제 안에 든 객체보다는 늘 길기 때문이다.
    객체로 시작했다가 깨졌거나 너무 깊이 겹친 조각은 글의 끝까지로 친다. 그 뒤에 읽히는 객체는 그 답의 안쪽일 수 있어서다.
    그런 조각이 하나도 없으면 첫 '{'부터 끝까지를, '{'가 없으면 글 전체를 돌려준다.
    """
    decoder, best, outside = json.JSONDecoder(), "", 0  # outside보다 앞에서 시작하는 '{'는 앞서 본 조각의 안쪽이다
    first = start = text.find("{")
    while start >= 0:
        try:
            end, whole = decoder.raw_decode(text, start)[1], True
        except RecursionError:  # 너무 깊이 겹친 글. 안쪽 '{'마다 같은 한도에 걸리므로 더 찾지 않는다
            return max(best, text[start:], key=len) if start >= outside else best
        except ValueError:
            end, whole = len(text) if OBJECT.match(text, start) else start, False
        if whole and _fits(text[start:end], shape):
            return text[start:end]
        if start >= outside:
            best, outside = max(best, text[start:end], key=len), end
        start = text.find("{", start + 1)
    return best or text[max(first, 0) :]


def _fits(part: str, shape: type[Shape]) -> bool:
    try:
        shape.model_validate_json(part)
    except ValidationError:
        return False
    return True


def _problems(error: ValidationError) -> str:
    """AI에게 돌려줄 '어디가 틀렸는지'. 다시 쓸 기회가 한 번뿐이라 거짓 안내를 빼고 여덟 줄까지 적는다. 더 있으면 몇 개가 남았는지 알린다.

    단계는 네 갈래 가운데 하나라, pydantic은 한 단계를 네 갈래에 모두 맞춰 보고 그 문제를 다 낸다.
    do가 다른 갈래의 문제는 거짓 안내가 되므로 빼고, do가 맞는 갈래의 문제만 갈래 이름 없이 적는다.
    do부터 틀린 단계는 어느 갈래인지 알 수 없어 do 한 줄만 적는다. 그 단계의 다른 칸은 짚지 않는다.
    """
    found = [(*_step(problem["loc"]), problem["msg"]) for problem in error.errors()]
    others = {(step, kind) for step, kind, inside, _ in found if inside == ("do",)}
    lines: list[str] = []
    for step, kind, inside, message in found:
        if kind and all((step, each) in others for each in KINDS):  # 맞는 갈래가 없으면 do부터 틀린 것이다
            inside, message = ("do",), ONE_OF
        elif (step, kind) in others:
            continue
        line = f"- {'.'.join(map(str, step + inside)) or '답'}: {message}"
        if line not in lines:
            lines.append(line)
    more = [f"그 밖에 문제가 {len(lines) - MOST}개 더 있다."] if len(lines) > MOST else []
    return "\n".join(lines[:MOST] + more)


def _step(place: tuple) -> tuple[tuple, str, tuple]:
    """문제가 난 자리를 (단계까지, 갈래, 단계 안의 칸)으로 나눈다. 단계 안이 아니면 갈래가 빈 글이다.

    갈래 이름은 steps의 번호 바로 뒤에만 온다. 다른 자리의 같은 글자는 AI가 지어낸 칸의 이름이다.
    """
    for at in range(2, len(place)):
        if place[at] in KINDS and isinstance(place[at - 1], int) and place[at - 2] == "steps":
            return place[:at], place[at], place[at + 1 :]
    return place, "", ()


def _unfit(error: ValidationError) -> NoAnswer:
    """다시 받은 답도 모양이 틀렸을 때 사람에게 알리는 글. AI에게 돌려주는 것과 같은 목록을 적는다."""
    return NoAnswer(f"{UNFIT}\n{_problems(error)}")


def _pause(reply: requests.Response) -> float | None:
    """요청이 몰렸다는 답이 얼마 뒤에 다시 오라고 하는가. 오늘 몫을 다 썼거나 오래 기다려야 하면 None."""
    if reply.headers.get("x-day-rate-limit-remaining") == "0":
        return None
    try:
        if "retry-after-ms" in reply.headers:
            seconds = float(reply.headers["retry-after-ms"]) / 1000
        else:
            seconds = float(reply.headers.get("retry-after", 1))
    except ValueError:
        return None
    return seconds if 0 <= seconds <= SHORT_WAIT else None


def _description(reply: requests.Response) -> str:
    try:
        return str(reply.json().get("description", ""))[:200]
    except (ValueError, AttributeError, RecursionError):
        return ""


class Claude:
    """Claude API. 로그인이나 키는 라이브러리가 이 컴퓨터의 설정에서 찾는다."""

    def __init__(self, name: str = CLAUDE, client: anthropic.Anthropic | None = None) -> None:
        self.name = name
        self.tokens = {"읽음": 0, "다시 읽음": 0, "씀": 0}
        self._client = client  # 없으면 처음 물을 때 만든다. 로그인 설정이 깨져 있으면 만들 때부터 오류가 나기 때문이다
        self._lock = threading.Lock()
        # 안전 분류기가 잘못 거절하면 같은 요청을 다른 Claude가 이어받는다. Haiku에는 이 기능이 없다
        self._backup = {} if "haiku" in name else {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

    def ask(self, system: str, text: str, shape: type[Answer]) -> Answer:
        for last in (False, True):
            try:
                return self._ask(system, text, shape)
            except NoAnswer:  # 끊기거나 모양이 깨진 답은 한 번만 다시 부탁한다
                if last:
                    raise
            except ValidationError as error:
                if last:
                    raise _unfit(error) from error
        raise AssertionError

    def _ask(self, system: str, text: str, shape: type[Answer]) -> Answer:
        try:
            reply = self._connect().beta.messages.parse(
                model=self.name,
                max_tokens=MAX_TOKENS,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": text}],
                output_config={"effort": "medium"},
                output_format=shape,
                **self._backup,
            )
        except anthropic.AuthenticationError as error:
            raise SignInNeeded from error
        except anthropic.RateLimitError as error:
            raise Busy from error
        except anthropic.APIConnectionError as error:  # 로그인을 새로 받는 창구에 닿지 못한 것도 여기다. 그래서 아래 로그인 문제보다 먼저 가린다
            raise Offline from error
        except anthropic.APIStatusError as error:
            raise Declined(error.status_code, error.message) from error
        except anthropic.WorkloadIdentityError as error:
            raise _renewal(error) from error
        except anthropic.CredentialsError as error:  # 이 컴퓨터의 로그인 파일이 없거나 읽을 수 없다
            raise SignInNeeded from error
        except anthropic.AnthropicError as error:  # 라이브러리의 그 밖의 오류도 다섯 가지 밖으로 나가지 않게 한다
            raise NoAnswer(str(error)) from error
        except RecursionError as error:  # 몸통이 너무 깊이 겹쳐 오면 라이브러리가 읽다가 파이썬의 한도에 걸린다
            raise NoAnswer("AI의 답을 읽지 못함") from error
        except TypeError as error:  # 라이브러리의 오류 가운데 TypeError이기도 한 것이 있어 맨 뒤에 둔다
            if "authentication" not in str(error):
                raise
            raise SignInNeeded from error
        with self._lock:  # 채점할 때는 여러 문제를 함께 묻는다
            self.tokens["읽음"] += reply.usage.input_tokens + (reply.usage.cache_creation_input_tokens or 0)
            self.tokens["다시 읽음"] += reply.usage.cache_read_input_tokens or 0
            self.tokens["씀"] += reply.usage.output_tokens
        if reply.stop_reason != "end_turn" or reply.parsed_output is None:
            raise NoAnswer(f"AI의 답이 끝까지 오지 않음: {reply.stop_reason}")
        return reply.parsed_output

    def _connect(self) -> anthropic.Anthropic:
        with self._lock:
            if self._client is None:
                self._client = anthropic.Anthropic()
            return self._client


def _renewal(error: anthropic.WorkloadIdentityError) -> Exception:
    """로그인을 새로 받다가 난 문제. 다시 로그인해서 풀리는 것만 로그인 탓으로 돌린다.

    창구가 로그인을 거절했을 때(400, 401, 403)와, 창구에 묻기 전에 이 컴퓨터의 로그인 파일에 빠진 것이 있을 때(상태 없음)가 그렇다.
    창구가 바쁘거나, 고장 났거나, 쓸 수 없는 답을 줬을 때는 다시 로그인해도 같다.
    """
    status = error.status_code
    if status == 429:
        return Busy()
    if status in (400, 401, 403) or (status is None and "refresh response" not in str(error)):
        return SignInNeeded()
    return Declined(status or 200, str(error))  # 200으로 온 답에 칸이 빠졌을 때 라이브러리는 상태를 적지 않고 글에만 적는다


def signed_in() -> bool:
    """이 컴퓨터에 Claude API 로그인이나 키가 있어 보이는가. 요청을 보내지 않고 설정만 본다."""
    try:
        client = anthropic.Anthropic()
    except anthropic.AnthropicError:
        return False
    return bool(client.api_key or client.auth_token or getattr(client, "credentials", None))


def named(name: str) -> Model:
    """이름으로 AI를 고른다. claude로 시작하면 Claude, 아니면 K-EXAONE."""
    return Claude(name) if name.startswith("claude") else Exaone(name)


def connected() -> Model | None:
    """이 컴퓨터에서 바로 쓸 수 있는 AI. 요청을 보내지 않고 설정만 본다.

    UP_MODEL로 고른 것이 있으면 그것, 없으면 K-EXAONE 키가 있을 때 K-EXAONE, 그다음 Claude 로그인. 아무것도 없으면 None.
    """
    chosen = os.environ.get(CHOSEN, "").strip()
    if chosen:
        return named(chosen)
    if exaone_key():
        return Exaone()
    if signed_in():
        return Claude()
    return None
