"""AI가 답하는 모양. AI에게 이 모양 그대로 답하게 하고, 받은 뒤에 한 번 더 확인한다."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

About = Literal["언제", "얼마나", "어떤 때", "무엇을", "끝난 뒤", "까닭"]
Weekday = Literal["월", "화", "수", "목", "금", "토", "일"]


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Wash(Shape):
    do: Literal["wash"]
    temp: float
    minutes: int
    at: str | None = Field(description="기다렸다가 시작하는 일이면 시작 시각(07:00). 앞일에 바로 이어지면 null")


class Rinse(Shape):
    do: Literal["rinse"]
    times: int
    at: str | None


class Spin(Shape):
    do: Literal["spin"]
    rpm: float
    minutes: int
    at: str | None


class Tumble(Shape):
    do: Literal["tumble"]
    minutes: int
    at: str | None


Step = Wash | Rinse | Spin | Tumble  # 단계는 do로 갈린다. 틀린 답을 돌려보낼 때 model이 제 갈래의 문제만 고르는 데 쓴다


class Event(Shape):
    minute: int = Field(description="시작하고 몇 분 뒤")
    name: Literal["door_open", "door_close"]


class Start(Shape):
    hour: int
    weekday: Weekday
    load_kg: float
    events: list[Event]


class Expect(Shape):
    steps: list[Step]
    notices: list[str] | None = Field(description="알림이 오는 시각 모두(07:08). 고객이 알림을 말하지 않았으면 null, 이 장면에서 오면 안 되면 []")
    sound: bool | None = Field(description="소리를 켜면 true, 끄면 false, 손대지 않으면 null")


class SceneCard(Shape):
    title: str
    start: Start
    expect: Expect

    def plain(self) -> dict:
        """core.scenes가 읽는 모양으로 바꾼다."""
        scene = self.model_dump(exclude_none=True)
        scene["start"]["events"] = [[event["minute"], event["name"]] for event in scene["start"]["events"]]
        return scene


class Said(Shape):
    what: str
    value: str


class Assumed(Shape):
    about: About
    what: str
    value: str
    why: str


class Ask(Shape):
    about: About
    question: str


class Design(Shape):
    """설계서. 코드를 쓰기 전에 고객의 말을 어떻게 알아들었는지 적는다."""

    lane: Literal["만들기", "되묻기", "못 만듦"]
    id: str = Field(description="영어 소문자와 빼기표로 된 짧은 이름. 예: night-spin")
    title: str = Field(description="고객에게 보일 기능 이름")
    said: list[Said] = Field(description="고객이 말한 값")
    assumed: list[Assumed] = Field(description="고객이 말하지 않아 내가 정한 값")
    asks: list[Ask] = Field(description="되묻기일 때만. 아니면 []")
    why: str = Field(description="못 만듦일 때 고객에게 할 말. 아니면 빈 글")
    scenes: list[SceneCard] = Field(description="만들기일 때만. 아니면 []")


class Doubt(Shape):
    number: int = Field(description="살필 것의 번호")
    verdict: Literal["이미 말함", "상관없음", "정해도 됨", "묻기"]
    why: str
    question: str = Field(description="묻기일 때 고객에게 할 말. 아니면 빈 글")


class SecondLook(Shape):
    """코드를 쓰기 전에 고객에게 더 물을 것이 남았는지 가린 결과."""

    doubts: list[Doubt] = Field(description="살필 것마다 하나씩")


class Written(Shape):
    """쓴 코드. 고쳐 쓸 때 장면이 틀렸다면 바로잡은 장면도 함께 낸다."""

    code: str
    scenes: list[SceneCard] | None = Field(description="장면이 고객의 말과 달라 고칠 때만 전체를 다시 적는다. 아니면 null")
    changed: str = Field(description="장면을 고쳤다면 어디가 고객의 말과 달랐나. 아니면 빈 글")
