"""AI 창구의 시험. 인터넷과 키 없이, 요청을 보내는 자리를 가짜로 바꿔서 본다."""

import json
import urllib.error

import pytest

from maker import model as m
from maker.model import Cached, Exaone, Fake, ModelError

SECRET = "test-key-not-real"


@pytest.fixture(autouse=True)
def with_key(monkeypatch):
    monkeypatch.setenv(m.KEY, SECRET)
    monkeypatch.delenv(m.EFFORT, raising=False)


def reply(content="답", status=200, heads=None, finish="stop", usage=None):
    body = {
        "choices": [{"finish_reason": finish, "message": {"content": content}}],
        "usage": usage or {"prompt_tokens": 10, "completion_tokens": 7, "completion_tokens_details": {"reasoning_tokens": 5}},
    }
    return status, heads or {}, json.dumps(body).encode("utf-8")


def posting(*replies):
    """차례대로 답하는 가짜 창구. sent에 보낸 것을 모은다."""
    queue, sent = list(replies), []

    def post(url, headers, body, wait):
        sent.append({"url": url, "headers": headers, "body": body, "wait": wait})
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return post, sent


def test_it_sends_the_guide_and_the_question_and_returns_the_text():
    post, sent = posting(reply(" 답입니다 \n", heads={"x-day-rate-limit-remaining": "86000"}))
    model = Exaone(post=post)
    assert model.ask("지시문", "물음") == "답입니다"
    body = sent[0]["body"]
    assert body["model"] == "k-exaone" and body["reasoning_effort"] == "low" and body["stream"] is False
    assert body["messages"] == [{"role": "system", "content": "지시문"}, {"role": "user", "content": "물음"}]
    assert sent[0]["headers"]["Authorization"] == f"Bearer {SECRET}"
    assert model.used == {"calls": 1, "read": 10, "wrote": 7, "thought": 5} and model.left_today == 86000
    assert model.last["hit"] is False and model.last["sec"] >= 0


def test_effort_comes_from_the_environment_only_when_the_api_takes_it(monkeypatch):
    monkeypatch.setenv(m.EFFORT, "HIGH")
    assert Exaone().effort == "high"
    monkeypatch.setenv(m.EFFORT, "medium")  # API가 받지 않는 값. 요청마다 거절당하지 않게 low로 둔다
    assert Exaone().effort == "low"
    assert Exaone(effort="max").effort == "max"


@pytest.mark.parametrize("value", ["", "   ", "키 값", "has space"])
def test_without_a_usable_key_nothing_is_sent(value, monkeypatch):
    monkeypatch.setenv(m.KEY, value)
    post, sent = posting(reply())
    with pytest.raises(ModelError) as error:
        Exaone(post=post).ask("지시문", "물음")
    assert error.value.code == "no_key" and sent == [] and m.connected() is None


def test_connected_only_looks_for_the_key():
    assert isinstance(m.connected(), Exaone)


@pytest.mark.parametrize("answer, code", [
    (reply(status=401), "no_key"),
    (reply(status=429, heads={"x-day-rate-limit-remaining": "0"}), "used_up"),
    (reply(status=429, heads={"retry-after": "60"}), "busy"),
    (reply(status=500), "declined"),
    (reply(content=""), "no_answer"),
    (reply(content=None), "no_answer"),
    (reply(finish="length"), "no_answer"),
    ((200, {}, b"not json"), "no_answer"),
    ((200, {}, b'{"choices": []}'), "no_answer"),
    (TimeoutError(), "slow"),
    (urllib.error.URLError(TimeoutError()), "slow"),
    (urllib.error.URLError("no route"), "offline"),
    (ConnectionResetError(), "offline"),
])
def test_every_failure_is_one_kind_of_error(answer, code):
    post, _ = posting(answer)
    with pytest.raises(ModelError) as error:
        Exaone(post=post).ask("지시문", "물음")
    assert error.value.code == code
    assert SECRET not in str(error.value)  # 키는 오류 글에도 나오지 않는다


def test_a_short_wait_is_waited_once_then_it_asks_again():
    naps = []
    post, sent = posting(reply(status=429, heads={"retry-after-ms": "1200"}), reply("이제 됨"))
    assert Exaone(post=post, sleep=naps.append).ask("지시문", "물음") == "이제 됨"
    assert naps == [1.2] and len(sent) == 2
    post, sent = posting(reply(status=429), reply(status=429))
    with pytest.raises(ModelError) as error:
        Exaone(post=post, sleep=naps.append).ask("지시문", "물음")
    assert error.value.code == "busy" and len(sent) == 2  # 한 번만 다시 보낸다


def test_the_fake_answers_in_order_and_keeps_what_it_was_asked():
    fake = Fake(["하나", ModelError("offline"), "셋"])
    assert fake.ask("가", "나") == "하나"
    with pytest.raises(ModelError):
        fake.ask("가", "다")
    assert fake.ask("가", "라") == "셋" and [text for _, text in fake.asked] == ["나", "다", "라"]
    with pytest.raises(ModelError) as error:
        fake.ask("가", "마")
    assert error.value.code == "no_answer"
    assert Fake(lambda system, text: text.upper()).ask("가", "abc") == "ABC"


def test_the_same_question_is_answered_from_the_store(tmp_path):
    path = tmp_path / "answers.json"
    fake = Fake(["첫 답", "둘째 답"], sec=12.5)
    cached = Cached(fake, path)
    assert cached.ask("지시문", "물음") == "첫 답" and cached.last == {"sec": 12.5, "hit": False}
    assert cached.ask("지시문", "물음") == "첫 답" and cached.last == {"sec": 12.5, "hit": True}  # 처음 걸린 시간을 기억한다
    assert cached.ask("지시문", "다른 물음") == "둘째 답"
    assert (cached.fresh, cached.hits, len(fake.asked)) == (2, 1, 2)
    again = Cached(Fake([]), path)  # 파일에서 다시 읽는다. 대역에 적어 둔 답이 없어도 된다
    assert again.ask("지시문", "물음") == "첫 답" and again.hits == 1


def test_a_different_guide_or_model_is_a_different_question():
    fake = Fake(["하나", "둘", "셋"])
    cached = Cached(fake)
    assert [cached.ask("지시문", "물음"), cached.ask("지시문 2", "물음")] == ["하나", "둘"]
    fake.name = "other"
    assert cached.ask("지시문", "물음") == "셋"


def test_the_store_does_not_keep_failures_and_the_limit_stops_new_calls(tmp_path):
    cached = Cached(Fake([ModelError("slow"), "답", "더는 안 부름"]), tmp_path / "a.json", limit=2)
    with pytest.raises(ModelError):
        cached.ask("지시문", "물음")
    assert cached.ask("지시문", "물음") == "답"  # 실패는 받아 두지 않아 다시 묻는다
    with pytest.raises(ModelError) as error:
        cached.ask("지시문", "새 물음")
    assert error.value.code == "used_up" and cached.fresh == 2
    assert cached.ask("지시문", "물음") == "답"  # 받아 둔 답은 횟수와 상관없이 쓴다


def test_the_key_is_not_written_into_the_store(tmp_path):
    path = tmp_path / "answers.json"
    post, _ = posting(reply("답"))
    Cached(Exaone(post=post), path).ask("지시문", "물음")
    assert SECRET not in path.read_text(encoding="utf-8")
