"""K-EXAONE 연결 시험. 인터넷 대신 이 컴퓨터에 띄운 가짜 창구로 보낸다. 진짜 키도 진짜 AI도 쓰지 않는다."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
import requests

from maker import model as ai
from maker.make import Talk, make
from maker.model import DEFAULT, EXAONE_KEY, Busy, Claude, Declined, Exaone, NoAnswer, Offline, SignInNeeded, connected, named
from maker.shapes import Design, SecondLook, Written
from tests.test_maker import GOOD, SLOW, design, look, scene, written

KEY = "test-key-not-real"
ANSWER = written(GOOD).model_dump_json()
BRACES = 'def feature(washer):\n    washer.notify(f"{washer.hour()}시에 끝났어요")\n    washer.notify("} 닫는 것과 { 여는 것")\n'
STEPS = "scenes.0.expect.steps"
WHOLE = design().model_dump_json()  # 장면과 단계처럼 객체 안에 객체가 있는 답
DEEP = '{"a":' * 5000  # 파이썬의 JSON 읽기가 되부름 한도에 걸릴 만큼 깊이 겹친 글


class Desk:
    """K-EXAONE 자리에 앉는 가짜 창구. 받은 요청을 적어 두고, 준비한 답을 차례로 낸다."""

    def __init__(self) -> None:
        self.sent: list[SimpleNamespace] = []
        self.replies: list[tuple[int, dict, object]] = []
        self.url = ""

    def will(self, *replies: tuple[int, dict, object]) -> "Desk":
        self.replies += replies
        return self


def said(content: str, finish: str = "stop", **usage) -> tuple[int, dict, dict]:
    """문서의 응답 예제와 같은 모양의 답. 문서대로 content 앞에 줄바꿈이 붙어 온다."""
    choice = {"finish_reason": finish, "index": 0, "message": {"role": "assistant", "content": f"\n\n{content}", "tool_calls": None}}
    usage = {"prompt_tokens": 22, "completion_tokens": 218, "total_tokens": 240, "reasoning_tokens": 209, **usage}
    return 200, {}, {"id": "1f30", "choices": [choice], "model": "k-exaone", "object": "chat.completion", "usage": usage}


def busy(**headers: str) -> tuple[int, dict, dict]:
    return 429, {name.replace("_", "-"): value for name, value in headers.items()}, {"result_code": 429, "description": "Too Many Requests"}


@pytest.fixture
def desk(monkeypatch):
    desk = Desk()

    class Window(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            desk.sent.append(SimpleNamespace(path=self.path, headers=dict(self.headers), body=body))
            status, headers, payload = desk.replies.pop(0)
            data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            for name, value in {"Content-Type": "application/json", "Content-Length": str(len(data)), **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Window)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()  # 끝낼 때 오래 기다리지 않게 자주 살핀다
    desk.url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
    monkeypatch.setenv(EXAONE_KEY, KEY)
    monkeypatch.delenv("EXAONE_EFFORT", raising=False)  # 이 컴퓨터에 정해 둔 생각의 세기가 시험에 끼어들지 않게 한다
    yield desk
    server.shutdown()
    server.server_close()


def exaone(desk: Desk, **more) -> Exaone:
    return Exaone(url=desk.url, **more)


# 보내는 모양과 받는 모양 ------------------------------------------------------------


def test_request_follows_the_documented_shape(desk):
    model = exaone(desk.will(said(ANSWER)))
    assert model.ask("규칙", "살살 탈수해 줘", Written).code == GOOD
    sent = desk.sent[0]
    assert sent.path == "/v1/chat/completions"
    assert sent.headers["Authorization"] == f"Bearer {KEY}" and sent.headers["Content-Type"] == "application/json"
    body = sent.body
    assert (body["model"], body["stream"], body["reasoning_effort"], body["max_tokens"]) == ("k-exaone", False, "low", 32_000)
    assert not {"response_format", "temperature", "top_p", "tools"} & body.keys()  # 문서에 없는 칸은 보내지 않고, 기본값이 권장값이다
    system, user = body["messages"]
    assert (system["role"], user) == ("system", {"role": "user", "content": "살살 탈수해 줘"})
    assert system["content"].startswith("규칙\n\n") and "JSON 객체 하나만" in system["content"]
    assert json.loads(system["content"][system["content"].index('{"') :]) == Written.model_json_schema()
    assert model.tokens == {"읽음": 22, "씀": 218, "그중 생각": 209}


def test_thinking_tokens_are_counted_where_the_real_reply_puts_them(desk):
    """실제 응답(2026-12-23)은 생각한 토큰을 usage.completion_tokens_details 안에 적어 보낸다."""
    real = {"prompt_tokens": 22, "completion_tokens": 53, "total_tokens": 75, "reasoning_tokens": None}
    real["completion_tokens_details"] = {"reasoning_tokens": 50, "text_tokens": None}
    model = exaone(desk.will(said(ANSWER, **real), said(ANSWER, **{**real, "completion_tokens_details": None})))
    model.ask("규칙", "살살 탈수해 줘", Written)
    assert model.tokens == {"읽음": 22, "씀": 53, "그중 생각": 50}
    model.ask("규칙", "살살 탈수해 줘", Written)  # 그 칸이 비어 와도 답은 읽는다
    assert model.tokens == {"읽음": 44, "씀": 106, "그중 생각": 50}


def test_default_name_and_effort_can_be_changed(desk):
    assert (DEFAULT, Exaone().name) == ("k-exaone", "k-exaone")
    exaone(desk.will(said(ANSWER)), name="k-exaone-next", effort="low").ask("", "", Written)
    assert (desk.sent[0].body["model"], desk.sent[0].body["reasoning_effort"]) == ("k-exaone-next", "low")


@pytest.mark.parametrize(("asked", "sent"), [("low", "low"), (" MAX ", "max"), ("high", "high"), ("", "low"), ("medium", "low"), ("빨리", "low")])
def test_effort_can_be_chosen_from_outside_and_an_unknown_one_is_not_sent(desk, monkeypatch, asked, sent):
    monkeypatch.setenv("EXAONE_EFFORT", asked)  # medium은 K-EXAONE이 받지 않는 값이다
    exaone(desk.will(said(ANSWER))).ask("", "", Written)
    assert desk.sent[0].body["reasoning_effort"] == sent


def test_effort_given_in_code_wins_over_the_one_from_outside(desk, monkeypatch):
    monkeypatch.setenv("EXAONE_EFFORT", "max")
    exaone(desk.will(said(ANSWER)), effort="low").ask("", "", Written)
    assert desk.sent[0].body["reasoning_effort"] == "low"


@pytest.mark.parametrize("wrap", ["{}", "```json\n{}\n```", "요청하신 코드입니다.\n{}\n도움이 되었길 바랍니다.", "{}\n\n", "\ufeff{}"])
def test_answer_with_a_fence_or_extra_words_is_still_read(desk, wrap):
    assert exaone(desk.will(said(wrap.replace("{}", ANSWER)))).ask("", "", Written).code == GOOD


@pytest.mark.parametrize(
    "before",
    [
        "설계서는 {만들기}로 정했습니다.\n",  # 앞말의 중괄호
        '갈래는 {"lane": "만들기"} 입니다.\n\n',  # 답이 아닌 작은 객체
        f"먼저 코드입니다.\n```python\n{BRACES}```\n이제 답입니다.\n",  # 울타리 안의 f-문자열
        '참고: {"note": "} 닫는 것과 { 여는 것"}\n',  # 문자열 안의 중괄호
    ],
)
def test_braces_before_the_answer_do_not_hide_it(desk, before):
    model = exaone(desk.will(said(before + written(BRACES).model_dump_json())))
    assert model.ask("", "", Written).code == BRACES
    assert len(desk.sent) == 1  # 하루 몫에서 한 번 더 부르지 않는다


def test_an_answer_with_objects_inside_is_read_whole(desk):
    whole = design().model_dump_json()  # 장면과 단계처럼 객체 안에 객체가 있다
    for reply in (f"설계서는 {{만들기}}입니다.\n{whole}", f'{{"설계서": {whole}}}'):  # 뒤의 것은 한 겹 싸서 보낸 답
        assert exaone(desk.will(said(reply))).ask("", "", Design) == design()
    assert len(desk.sent) == 2


def test_korean_and_code_survive_the_round_trip(desk):
    code = 'def feature(washer):\n    washer.notify("끝났어요 \\"꺼내 주세요\\"")\n'
    reply = exaone(desk.will(said(written(code, changed="밤 → 낮").model_dump_json()))).ask("규칙: 밤에는 살살", "말", Written)
    assert (reply.code, reply.changed) == (code, "밤 → 낮")
    assert "밤에는 살살" in desk.sent[0].body["messages"][0]["content"]


# 모양이 깨진 답 ------------------------------------------------------------------


def test_wrong_shape_is_explained_and_asked_again_once(desk):
    wrong = '{"code": "def feature(washer): pass", "extra": 1}'  # scenes, changed가 없고 없는 칸이 있다
    model = exaone(desk.will(said(wrong), said(ANSWER)))
    assert model.ask("규칙", "말", Written).code == GOOD
    again = desk.sent[1].body["messages"]
    assert [message["role"] for message in again] == ["system", "user", "assistant", "user"]
    assert again[2]["content"] == wrong
    for part in ("scenes", "changed", "extra", "JSON 객체 하나"):
        assert part in again[3]["content"]
    assert model.tokens["읽음"] == 44  # 다시 물은 것도 센다


def card(*steps: object) -> str:
    """장면 하나에 이 단계들을 넣은 만들기 설계서. 틀린 모양도 그대로 보낼 수 있게 글로 낸다."""
    one = scene()
    one["expect"]["steps"] = list(steps)
    return json.dumps({**design().model_dump(), "scenes": [one]}, ensure_ascii=False)


def told_again(desk: Desk, wrong: str, shape: type = Design) -> list[str]:
    """틀린 답을 받고 AI에게 돌려준 '어디가 틀렸는지'. 한 줄에 하나씩이다."""
    good = design() if shape is Design else written(GOOD)
    exaone(desk.will(said(wrong), said(good.model_dump_json()))).ask("규칙", "말", shape)
    return [line[2:] for line in desk.sent[1].body["messages"][3]["content"].split("\n") if line.startswith("- ")]


def places(lines: list[str]) -> list[str]:
    return [line.split(":")[0] for line in lines]


@pytest.mark.parametrize(
    "reply",
    [
        '갈래는 {"lane": "만들기"} 입니다.\n{}',  # 앞말의 작은 객체
        "설계서는 {만들기}입니다.\n{}",  # 앞말의 중괄호
        '{}\n참고: {"lane": "만들기"}',  # 뒷말의 작은 객체
    ],
)
def test_when_no_object_fits_the_one_that_was_the_answer_is_explained(desk, reply):
    """예전 시험(…the_first_one_is_explained)은 맨 앞 조각을 설명하는 것을 지켰다. 그러면 AI가 적어 낸 code, scenes, changed가 없다고 알리게 된다."""
    wrong = '{"code": 3, "scenes": null, "changed": ""}'
    assert told_again(desk, reply.replace("{}", wrong), Written) == ["code: Input should be a valid string"]


@pytest.mark.parametrize(
    "wrong",
    [WHOLE[:-1] + ",}", WHOLE.replace('"살살 탈수"', '"살살 "탈수""'), WHOLE[:-2], '갈래는 {"lane": "만들기"} 입니다.\n' + DEEP],
    ids=["끝에 쉼표", "따옴표를 그대로 씀", "끝이 잘림", "앞말 뒤에 깊이 겹침"],  # 둘째 것은 장면보다 앞에서 깨진다
)
def test_an_answer_that_is_broken_json_is_explained_as_broken(desk, wrong):
    """깨진 답 안에도 온전한 객체(장면, 단계)가 있다. 그것을 답으로 골라 엉뚱한 칸 이야기를 하지 않는다."""
    lines = told_again(desk, wrong)
    assert places(lines) == ["답"] and "Invalid JSON" in lines[0]


@pytest.mark.parametrize(
    "step, place, words",
    [
        ({"do": "spin", "rpm": 600, "minutes": 5}, f"{STEPS}.0.at", []),  # at을 빠뜨린 탈수
        ({"do": "wash", "temp": "뜨겁게", "minutes": 30, "at": None}, f"{STEPS}.0.temp", []),  # 칸 하나만 틀린 세탁
        ({"do": "dry", "minutes": 5, "at": None}, f"{STEPS}.0.do", ["wash", "rinse", "spin", "tumble"]),  # 없는 일
        ({"rpm": 600, "minutes": 5, "at": None}, f"{STEPS}.0.do", ["wash", "rinse", "spin", "tumble"]),  # do가 없음
        ("spin", f"{STEPS}.0", []),  # 객체가 아님
    ],
)
def test_a_wrong_step_is_explained_by_its_real_cause_only(desk, step, place, words):
    """단계는 네 가지 가운데 하나라 pydantic은 네 갈래에 맞춰 본 문제를 모두 낸다. AI에게는 제 갈래의 문제만 간다."""
    lines = told_again(desk, card(step))
    assert places(lines) == [place]
    assert not [word for word in words if word not in lines[0]]


def test_problems_above_and_inside_steps_are_told_together(desk):
    steps = [{"do": "wash", "temp": 40, "minutes": 30}, {"do": "rinse", "times": 2}, {"do": "spin", "rpm": 800, "minutes": 5}]
    wrong = json.loads(card(*steps))  # 세 단계 모두 at이 없다
    del wrong["why"], wrong["scenes"][0]["expect"]["sound"]
    lines = told_again(desk, json.dumps({**wrong, "lane": "만들자"}, ensure_ascii=False))
    assert places(lines) == ["lane", "why", f"{STEPS}.0.at", f"{STEPS}.1.at", f"{STEPS}.2.at", "scenes.0.expect.sound"]


@pytest.mark.parametrize(
    "more, place",
    [
        ({"Spin": 1}, "Spin"),  # 맨 위에 지어낸 칸
        ({"scenes": [{**scene(), "expect": {**scene()["expect"], "Tumble": 1}}]}, "scenes.0.expect.Tumble"),  # 장면 안에 지어낸 칸
    ],
)
def test_a_made_up_field_named_like_a_kind_of_step_keeps_its_name(desk, more, place):
    """갈래 이름(Wash, Rinse, Spin, Tumble)은 단계 번호 바로 뒤에 올 때만 갈래다. 다른 자리에서는 AI가 지어낸 칸의 이름이다."""
    wrong = json.dumps({**design().model_dump(), **more}, ensure_ascii=False)
    assert told_again(desk, wrong) == [f"{place}: Extra inputs are not permitted"]


def test_a_step_wrong_in_do_and_elsewhere_gets_one_line_that_is_enough(desk):
    """do가 틀리면 어느 갈래인지 알 수 없어 다른 칸은 짚지 못한다. 그래서 그 한 줄에서, 고른 일의 칸을 Schema대로 모두 적으라고 함께 말한다."""
    lines = told_again(desk, card({"action": "spin", "rpm": 600, "minutes": 5}))  # do도 at도 없다
    assert places(lines) == [f"{STEPS}.0.do"] and "required" in lines[0]
    sent = json.loads(desk.sent[0].body["messages"][0]["content"].rsplit("\n", 1)[1])["$defs"]
    for kind in ("Wash", "Rinse", "Spin", "Tumble"):  # 그 줄이 가리키는 이름과 값이 보낸 Schema에 그대로 있다
        fields = sent[kind]
        assert kind in lines[0] and fields["properties"]["do"]["const"] in lines[0] and "at" in fields["required"]
        assert set(fields["required"]) == set(fields["properties"]) and fields["additionalProperties"] is False  # 'required에 있는 칸만 모두'


def test_many_problems_are_cut_to_eight_and_the_rest_are_counted(desk):
    """예전 이름은 test_many_problems_are_cut_to_eight_real_ones. 잘린 것이 있으면 몇 개인지 알리는 줄을 더 본다."""
    lines = told_again(desk, card(*[{"do": "spin", "rpm": 800, "minutes": 5}] * 12))
    assert places(lines) == [f"{STEPS}.{number}.at" for number in range(8)]
    assert "\n그 밖에 문제가 4개 더 있다.\n" in desk.sent[1].body["messages"][3]["content"]


def test_eight_problems_are_all_told_and_nothing_is_said_to_be_left(desk):
    lines = told_again(desk, card(*[{"do": "spin", "rpm": 800, "minutes": 5}] * 8))
    assert len(lines) == 8 and "그 밖에" not in desk.sent[1].body["messages"][3]["content"]


@pytest.mark.parametrize(
    "wrong",
    ['{"code": "잘', "죄송하지만 만들 수 없어요.", "[]", '{"code": 3, "scenes": null, "changed": ""}', pytest.param(DEEP, id="깊이 겹침")],
)
def test_two_wrong_answers_end_the_request(desk, wrong):
    with pytest.raises(NoAnswer):
        exaone(desk.will(said(wrong), said(wrong))).ask("", "", Written)
    assert len(desk.sent) == 2


def test_a_person_reads_the_same_short_list_when_both_answers_have_the_wrong_shape(desk):
    """명령과 채점 기록에 찍히는 글이다. pydantic의 글 그대로면 엉뚱한 갈래 이야기와 영어 주소가 섞인다."""
    wrong = card({"do": "spin", "rpm": 600, "minutes": 5})
    with pytest.raises(NoAnswer) as told:
        exaone(desk.will(said(wrong), said(wrong))).ask("", "", Design)
    assert str(told.value) == f"AI의 답이 약속한 모양과 다릅니다.\n- {STEPS}.0.at: Field required"


@pytest.mark.parametrize(
    "reply",
    [
        said(ANSWER, finish="length"),
        said("", finish="stop"),
        (200, {}, {"id": "1", "choices": []}),
        (200, {}, {"choices": [{"finish_reason": "stop", "message": {"content": None}}]}),
        (200, {}, ["목록"]),
        (200, {}, "<html>점검 중</html>".encode()),
        (200, {}, DEEP.encode()),
    ],
)
def test_cut_or_unreadable_answers_are_not_used_and_not_asked_again(desk, reply):
    with pytest.raises(NoAnswer):
        exaone(desk.will(reply)).ask("", "", Written)
    assert len(desk.sent) == 1  # 하루에 쓸 수 있는 횟수가 정해져 있어 같은 것을 또 보내지 않는다


# 빈 값 ---------------------------------------------------------------------


def test_instruction_tells_empty_values_the_way_the_schema_takes_them():
    """설계서는 늘 asks와 scenes 가운데 하나가 빈다. 지시문이 거기에 null을 적으라고 하면 설계서마다 한 번씩 더 부르게 된다."""
    assert "값이 없으면 null" not in ai.FORMAT
    for part in ('"type": "null"', "[]", '""'):  # null은 Schema에 그렇게 적힌 칸에만, 나머지는 빈 목록과 빈 글
        assert part in ai.FORMAT


def test_schema_marks_exactly_the_fields_that_take_null():
    marked = set()
    for shape in (Design, SecondLook, Written):
        schema = shape.model_json_schema()
        for part in (schema, *schema.get("$defs", {}).values()):
            marked |= {f"{part['title']}.{name}" for name, field in part["properties"].items() if {"type": "null"} in field.get("anyOf", [])}
    assert marked == {"Wash.at", "Rinse.at", "Spin.at", "Tumble.at", "Expect.notices", "Expect.sound", "Written.scenes"}
    assert '"type": "null"' in json.dumps(Written.model_json_schema())  # 지시문이 가리키는 글자 그대로 보낸다


def test_null_where_the_schema_wants_a_list_costs_a_second_call(desk):
    """받는 쪽은 Schema대로만 받는다. 그래서 빈 목록 자리에 null을 적으라고 시키면 안 된다."""
    asked = design("되묻기").model_dump()
    replies = [json.dumps(answer, ensure_ascii=False) for answer in ({**asked, "scenes": None}, asked)]
    assert exaone(desk.will(*map(said, replies))).ask("", "", Design).lane == "되묻기"
    assert len(desk.sent) == 2 and "- scenes:" in desk.sent[1].body["messages"][3]["content"]


# 키 ----------------------------------------------------------------------


@pytest.mark.parametrize("key", [None, "", "   ", "두 글자", "abc def", "abc\ndef", "키-한글"])
def test_missing_or_odd_key_asks_to_set_it_without_sending_anything(desk, monkeypatch, key):
    if key is None:
        monkeypatch.delenv(EXAONE_KEY)
    else:
        monkeypatch.setenv(EXAONE_KEY, key)
    with pytest.raises(SignInNeeded, match=EXAONE_KEY):
        exaone(desk).ask("", "", Written)
    assert desk.sent == []


def test_key_with_spaces_around_it_is_trimmed(desk, monkeypatch):
    monkeypatch.setenv(EXAONE_KEY, f"  {KEY}\n")
    exaone(desk.will(said(ANSWER))).ask("", "", Written)
    assert desk.sent[0].headers["Authorization"] == f"Bearer {KEY}"


def test_refused_key_asks_to_get_a_new_one(desk):
    with pytest.raises(SignInNeeded, match="30일") as told:
        exaone(desk.will((401, {}, {"result_code": 401, "description": f"invalid key {KEY}"}))).ask("", "", Written)
    assert KEY not in str(told.value)


# 한도와 그 밖의 거절 ----------------------------------------------------------------


def test_brief_rate_limit_is_waited_out(desk):
    waits: list[float] = []
    model = exaone(desk.will(busy(retry_after="1", retry_after_ms="630"), said(ANSWER)), wait=waits.append)
    assert model.ask("", "", Written).code == GOOD
    assert waits == [0.63] and len(desk.sent) == 2


def test_rate_limit_that_does_not_clear_is_told(desk):
    waits: list[float] = []
    with pytest.raises(Busy) as told:
        exaone(desk.will(busy(), busy(retry_after="2"), busy()), wait=waits.append).ask("", "", Written)
    assert not told.value.today and "잠시 뒤" in str(told.value)
    assert waits == [1.0, 2.0] and len(desk.sent) == 3


@pytest.mark.parametrize(
    "headers, today",
    [({"x_day_rate_limit_remaining": "0", "retry_after": "1"}, True), ({"retry_after": "3600"}, False), ({"retry_after": "soon"}, False)],
)
def test_daily_limit_or_a_long_wait_is_told_at_once(desk, headers, today):
    waits: list[float] = []
    with pytest.raises(Busy) as told:
        exaone(desk.will(busy(**headers)), wait=waits.append).ask("", "", Written)
    assert told.value.today is today and ("내일" in str(told.value)) is today
    assert waits == [] and len(desk.sent) == 1


@pytest.mark.parametrize(
    "reply, why",
    [
        ((500, {}, {"result_code": 500, "description": "temporary issue"}), "temporary issue"),
        ((400, {}, {"result_code": 400, "description": "input tokens + max_tokens too large"}), "too large"),
        ((502, {}, "<html>Bad Gateway</html>".encode()), "502"),
        ((404, {}, ["목록"]), "404"),
        ((500, {}, DEEP.encode()), "500"),
    ],
)
def test_other_refusals_carry_the_status_and_the_reason(desk, reply, why):
    with pytest.raises(Declined) as told:
        exaone(desk.will(reply)).ask("", "", Written)
    assert told.value.status == reply[0] and why in str(told.value) and KEY not in str(told.value)
    assert len(desk.sent) == 1


@pytest.mark.parametrize("trouble", [requests.ConnectionError("끊김"), requests.ReadTimeout("늦음"), requests.exceptions.SSLError("인증서")])
def test_unreachable_server_is_told_as_offline(monkeypatch, trouble):
    monkeypatch.setenv(EXAONE_KEY, KEY)

    def post(*args, **more):
        raise trouble

    monkeypatch.setattr(ai.requests, "post", post)
    with pytest.raises(Offline, match="연결"):
        Exaone().ask("", "", Written)


def test_request_goes_to_the_documented_address_with_a_time_limit(monkeypatch):
    monkeypatch.setenv(EXAONE_KEY, KEY)
    seen = {}

    def post(url, **more):
        seen.update(url=url, **more)
        raise requests.ConnectionError

    monkeypatch.setattr(ai.requests, "post", post)
    with pytest.raises(Offline):
        Exaone().ask("", "", Written)
    assert seen["url"] == "https://api.exaone.ai/v1/chat/completions" and seen["timeout"] == (10, 600)


# 어느 AI를 쓸까 ------------------------------------------------------------------


def test_k_exaone_is_the_default_and_claude_is_picked_by_name(monkeypatch):
    monkeypatch.delenv(ai.CHOSEN, raising=False)
    monkeypatch.setattr(ai, "signed_in", lambda: True)
    monkeypatch.setattr(ai.anthropic, "Anthropic", lambda: SimpleNamespace())
    assert isinstance(named(DEFAULT), Exaone) and isinstance(named("claude-haiku-5-5"), Claude)
    monkeypatch.setenv(EXAONE_KEY, KEY)
    assert isinstance(connected(), Exaone)  # 둘 다 되면 K-EXAONE
    monkeypatch.delenv(EXAONE_KEY)
    assert isinstance(connected(), Claude) and connected().name == "claude-opus-5-6"
    monkeypatch.setattr(ai, "signed_in", lambda: False)
    assert connected() is None
    monkeypatch.setenv(EXAONE_KEY, KEY)
    monkeypatch.setenv(ai.CHOSEN, "claude-sonnet-5-6")
    assert (type(connected()), connected().name) == (Claude, "claude-sonnet-5-6")  # 고른 것이 있으면 그것


# 말 한마디가 기능이 되기까지 ------------------------------------------------------------


def test_a_request_becomes_a_tested_feature_through_k_exaone(desk):
    """되묻기, 한 번 더 살피기, 틀린 코드 고쳐 쓰기까지 진짜 요청 모양으로 지나간다."""
    answers = [design("되묻기"), design(), look("이미 말함"), written(SLOW), written(GOOD)]
    desk.will(*(said(answer.model_dump_json()) for answer in answers))
    model, talk, told = exaone(desk), Talk("살살 탈수해 줘"), []
    made = make(model, talk, told.append)
    assert made.status == "되묻는 중" and [ask.question for ask in made.design.asks] == ["얼마나 살살 할까요?"]
    talk.turns.append(("얼마나 살살 할까요?", "800으로 5분"))
    made = make(model, talk, told.append)
    assert (made.status, made.code, len(made.tries)) == ("시험 통과", GOOD, 2)
    asked = [json.loads(sent.body["messages"][0]["content"].rsplit("\n", 1)[1])["title"] for sent in desk.sent]
    assert asked == [shape.__name__ for shape in (Design, Design, SecondLook, Written, Written)]
    assert "800으로 5분" in desk.sent[1].body["messages"][1]["content"] and desk.replies == []


def test_exam_asks_k_exaone_one_question_at_a_time(desk):
    """초 단위 한도가 있어, 채점할 때 여러 문제를 한꺼번에 보내지 않는다."""
    from evals.answer import sit

    busy_now, most = 0, 0
    lock = threading.Lock()
    model = exaone(desk)

    def ask(system, text, shape):
        nonlocal busy_now, most
        with lock:
            busy_now += 1
            most = max(most, busy_now)
        threading.Event().wait(0.02)
        with lock:
            busy_now -= 1
        return design("못 만듦", why="안 돼요")

    model.ask = ask
    questions = [{"id": f"q{number}", "text": "문을 열어 줘"} for number in range(6)]
    runs = sit(model, {"questions": questions}, 1)
    assert most == 1 and len(runs[0]) == 6


# 휴대폰에서 세탁기까지 ----------------------------------------------------------------


def test_the_phone_gets_a_feature_from_k_exaone_and_puts_it_in_the_washer(desk, tmp_path):
    from screen.home import STARTERS, Home
    from tests.test_home import card, mine

    answers = [design("되묻기"), design(), look("이미 말함"), written(SLOW), written(GOOD)]
    home = Home(tmp_path, exaone(desk.will(*(said(answer.model_dump_json()) for answer in answers))))
    view = home.view()["phone"]
    assert not home.prepared and view["note"] == "" and view["chips"] == list(STARTERS)
    home.say("살살 탈수해 줘")
    assert home.status == "되묻는 중" and home.messages[-1]["asks"] == ["얼마나 살살 할까요?"]
    home.say("800으로 5분")
    assert home.status == "승인 대기" and card(home)["title"] == "살살 탈수" and mine(home) == []
    home.say("넣어 줘")
    assert home.status == "설치됨" and mine(home) == ["살살 탈수"]
    assert len(desk.sent) == 5 and desk.replies == []


def test_a_key_that_stopped_working_hands_over_to_prepared_answers(desk, tmp_path):
    from screen.home import Home
    from tests.test_home import ASKED

    home = Home(tmp_path, exaone(desk.will((401, {}, {"result_code": 401, "description": "expired"}))))
    home.say(ASKED)
    assert home.prepared and home.status == "되묻는 중"  # 고객이 한 말은 버리지 않고 준비한 답으로 이어 간다
    assert "받아들여지지" in home.view()["phone"]["note"] and len(desk.sent) == 1


def test_todays_calls_used_up_is_told_on_the_phone(desk, tmp_path):
    from screen.home import Home
    from tests.test_home import last

    home = Home(tmp_path, exaone(desk.will(busy(x_day_rate_limit_remaining="0"))))
    home.say("살살 탈수해 줘")
    assert "내일" in last(home)["text"] and (home.talk, home.offer, home.status) == (None, None, "")
    assert not home.prepared  # 내일이면 다시 되므로 준비한 답으로 바꾸지 않는다
